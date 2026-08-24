import { exec } from 'node:child_process'
import { promisify } from 'node:util'
import { inflateRawSync, inflateSync } from 'node:zlib'

const execAsync = promisify(exec)

export const TEXT_EXTENSIONS = new Set(['.md', '.txt', '.csv'])
export const OFFICE_EXTENSIONS = new Set(['.docx', '.xlsx'])
export const PDF_EXTENSIONS = new Set(['.pdf'])
export const IMAGE_EXTENSIONS = new Set(['.png', '.jpg', '.jpeg', '.webp'])
export const LEGACY_OFFICE_EXTENSIONS = new Set(['.xls'])
export const SUPPORTED_EXTENSIONS = new Set([
  ...TEXT_EXTENSIONS,
  ...OFFICE_EXTENSIONS,
  ...PDF_EXTENSIONS,
  ...IMAGE_EXTENSIONS,
  ...LEGACY_OFFICE_EXTENSIONS,
])

export async function parseAttachment(filename, content, options = {}) {
  const extension = extensionOf(filename)
  const buffer = Buffer.isBuffer(content) ? content : Buffer.from(content)

  if (!SUPPORTED_EXTENSIONS.has(extension)) {
    return result({
      status: 'unsupported_type',
      warnings: [`Unsupported attachment type: ${extension || 'unknown'}.`],
    })
  }

  try {
    if (TEXT_EXTENSIONS.has(extension)) return parseText(buffer)
    if (extension === '.docx') return parseDocx(buffer)
    if (extension === '.xlsx') return parseXlsx(buffer)
    if (extension === '.pdf') return parsePdf(buffer)
    if (extension === '.xls') {
      return result({
        status: 'parser_missing',
        parser: 'legacy_xls',
        warnings: [
          'Legacy .xls parsing is not available in this V8 build. Please save the workbook as .xlsx, or configure a server-side Excel parser adapter.',
        ],
      })
    }
    if (IMAGE_EXTENSIONS.has(extension)) return parseImage(buffer, options)
  } catch (error) {
    return result({
      status: 'parse_failed',
      parser: parserNameForExtension(extension),
      warnings: [`Attachment parse failed: ${publicErrorText(error)}`],
    })
  }

  return result({
    status: 'unsupported_type',
    warnings: [`Unsupported attachment type: ${extension || 'unknown'}.`],
  })
}

function parseText(buffer) {
  const text = decodeText(buffer)
  return result({
    parser: 'plain_text',
    sections: text ? [{ text, location: null }] : [],
  })
}

function parseDocx(buffer) {
  const entries = readZipEntries(buffer)
  const paths = [
    'word/document.xml',
    ...[...entries.keys()]
      .filter(path => /^word\/(?:header|footer|footnotes|endnotes|comments)\d*\.xml$/i.test(path))
      .sort(),
  ]
  const sections = []

  for (const path of paths) {
    const xml = entries.get(path)
    if (!xml) continue
    const text = extractWordXmlText(xml.toString('utf8'))
    if (text) {
      sections.push({
        text,
        location: docxLocation(path),
      })
    }
  }

  return result({
    parser: 'docx_ooxml',
    sections,
    warnings: sections.length ? [] : ['No readable text was found in the DOCX document body.'],
  })
}

function parseXlsx(buffer) {
  const entries = readZipEntries(buffer)
  const workbookXml = entries.get('xl/workbook.xml')?.toString('utf8') ?? ''
  const relsXml = entries.get('xl/_rels/workbook.xml.rels')?.toString('utf8') ?? ''
  const sharedStrings = parseSharedStrings(entries.get('xl/sharedStrings.xml')?.toString('utf8') ?? '')
  const sheetRefs = parseWorkbookSheets(workbookXml, relsXml)
  const worksheetPaths = sheetRefs.length
    ? sheetRefs
    : [...entries.keys()]
      .filter(path => /^xl\/worksheets\/sheet\d+\.xml$/i.test(path))
      .sort()
      .map((path, index) => ({ name: `Sheet${index + 1}`, path }))
  const sections = []

  for (const sheet of worksheetPaths) {
    const xml = entries.get(sheet.path)
    if (!xml) continue
    const text = extractWorksheetText(xml.toString('utf8'), sharedStrings)
    if (text) {
      sections.push({
        text,
        location: `sheet=${sheet.name}`,
      })
    }
  }

  return result({
    parser: 'xlsx_ooxml',
    sections,
    warnings: sections.length ? [] : ['No readable cell values were found in the XLSX workbook.'],
  })
}

function parsePdf(buffer) {
  const { text, warnings } = extractPdfText(buffer)
  return result({
    parser: 'pdf_text_layer',
    sections: text ? [{ text, location: 'PDF text layer' }] : [],
    warnings: text
      ? warnings
      : [
          ...warnings,
          'No readable text was extracted from the PDF. Scanned, encrypted, or CID-font PDFs require OCR or a stronger PDF parser adapter.',
        ],
  })
}

async function parseImage(buffer, options) {
  const commandTemplate = String(options.ocrCommand ?? '').trim()
  const originalPath = options.originalPath ? String(options.originalPath) : ''

  if (!commandTemplate || !originalPath) {
    return result({
      status: 'parser_missing',
      parser: 'image_ocr',
      metadata: imageMetadata(buffer),
      warnings: [
        'Image OCR is not configured. Configure ATTACHMENT_OCR_COMMAND on the backend to extract text from image attachments.',
      ],
    })
  }

  const command = commandTemplate.includes('{file}')
    ? commandTemplate.replaceAll('{file}', shellQuote(originalPath))
    : `${commandTemplate} ${shellQuote(originalPath)}`
  const { stdout, stderr } = await execAsync(command, {
    timeout: positive(options.ocrTimeoutMs, 60000),
    maxBuffer: 10 * 1024 * 1024,
  })
  const text = normalizeExtractedText(stdout)
  return result({
    parser: 'image_ocr',
    metadata: imageMetadata(buffer),
    sections: text ? [{ text, location: 'OCR' }] : [],
    warnings: [
      ...(stderr?.trim() ? [`OCR warning: ${stderr.trim().slice(0, 240)}`] : []),
      ...(text ? [] : ['OCR completed but returned no readable text.']),
    ],
  })
}

function readZipEntries(buffer) {
  const eocdOffset = findEndOfCentralDirectory(buffer)
  if (eocdOffset < 0) throw new Error('ZIP end-of-central-directory record was not found.')

  const entryCount = buffer.readUInt16LE(eocdOffset + 10)
  const centralDirectorySize = buffer.readUInt32LE(eocdOffset + 12)
  const centralDirectoryOffset = buffer.readUInt32LE(eocdOffset + 16)
  const entries = new Map()
  let offset = centralDirectoryOffset
  const end = centralDirectoryOffset + centralDirectorySize

  for (let index = 0; index < entryCount && offset < end; index += 1) {
    if (buffer.readUInt32LE(offset) !== 0x02014b50) {
      throw new Error('Invalid ZIP central directory entry.')
    }

    const method = buffer.readUInt16LE(offset + 10)
    const compressedSize = buffer.readUInt32LE(offset + 20)
    const uncompressedSize = buffer.readUInt32LE(offset + 24)
    const nameLength = buffer.readUInt16LE(offset + 28)
    const extraLength = buffer.readUInt16LE(offset + 30)
    const commentLength = buffer.readUInt16LE(offset + 32)
    const localHeaderOffset = buffer.readUInt32LE(offset + 42)
    if ([compressedSize, uncompressedSize, localHeaderOffset].includes(0xffffffff)) {
      throw new Error('ZIP64 attachments require an external parser adapter.')
    }

    const name = normalizeZipPath(buffer.toString('utf8', offset + 46, offset + 46 + nameLength))
    const data = readZipEntryData(buffer, {
      method,
      compressedSize,
      name,
      localHeaderOffset,
    })
    if (!name.endsWith('/')) entries.set(name, data)
    offset += 46 + nameLength + extraLength + commentLength
  }

  return entries
}

function readZipEntryData(buffer, { method, compressedSize, name, localHeaderOffset }) {
  if (buffer.readUInt32LE(localHeaderOffset) !== 0x04034b50) {
    throw new Error(`Invalid local ZIP header for ${name}.`)
  }
  const localNameLength = buffer.readUInt16LE(localHeaderOffset + 26)
  const localExtraLength = buffer.readUInt16LE(localHeaderOffset + 28)
  const start = localHeaderOffset + 30 + localNameLength + localExtraLength
  const compressed = buffer.slice(start, start + compressedSize)

  if (method === 0) return compressed
  if (method === 8) return inflateRawSync(compressed)
  throw new Error(`Unsupported ZIP compression method ${method} for ${name}.`)
}

function findEndOfCentralDirectory(buffer) {
  const minOffset = Math.max(0, buffer.length - 0xffff - 22)
  for (let offset = buffer.length - 22; offset >= minOffset; offset -= 1) {
    if (buffer.readUInt32LE(offset) === 0x06054b50) return offset
  }
  return -1
}

function normalizeZipPath(path) {
  return String(path ?? '').replace(/\\/g, '/').replace(/^\/+/, '')
}

function extractWordXmlText(xml) {
  const paragraphs = []
  const paragraphRegex = /<(?:[A-Za-z_][\w.-]*:)?p\b[\s\S]*?<\/(?:[A-Za-z_][\w.-]*:)?p>/g
  for (const match of xml.matchAll(paragraphRegex)) {
    const text = extractWordTextRuns(match[0])
    if (text.trim()) paragraphs.push(text.trim())
  }

  if (!paragraphs.length) {
    const text = extractWordTextRuns(xml).trim()
    if (text) paragraphs.push(text)
  }

  return normalizeExtractedText(paragraphs.join('\n'))
}

function extractWordTextRuns(fragment) {
  const expanded = fragment
    .replace(/<(?:[A-Za-z_][\w.-]*:)?tab\b[^>]*\/>/g, '<w:t>\t</w:t>')
    .replace(/<(?:[A-Za-z_][\w.-]*:)?br\b[^>]*\/>/g, '<w:t>\n</w:t>')
  const parts = []
  const textRegex = /<(?:[A-Za-z_][\w.-]*:)?t\b[^>]*>([\s\S]*?)<\/(?:[A-Za-z_][\w.-]*:)?t>/g
  for (const match of expanded.matchAll(textRegex)) {
    parts.push(decodeXmlEntities(stripXmlTags(match[1])))
  }
  return parts.join('')
}

function docxLocation(path) {
  if (path === 'word/document.xml') return 'document'
  return path.replace(/^word\//, '').replace(/\.xml$/i, '')
}

function parseSharedStrings(xml) {
  if (!xml) return []
  const values = []
  const regex = /<si\b[\s\S]*?<\/si>/g
  for (const match of xml.matchAll(regex)) {
    values.push(extractGenericXmlText(match[0]))
  }
  return values
}

function parseWorkbookSheets(workbookXml, relsXml) {
  if (!workbookXml) return []
  const relTargets = new Map()
  for (const tag of relsXml.match(/<Relationship\b[^>]*\/?>/g) ?? []) {
    const attrs = parseXmlAttributes(tag)
    if (attrs.Id && attrs.Target) relTargets.set(attrs.Id, resolveXlsxTarget(attrs.Target))
  }

  const sheets = []
  for (const tag of workbookXml.match(/<sheet\b[^>]*\/?>/g) ?? []) {
    const attrs = parseXmlAttributes(tag)
    const relId = attrs['r:id']
    const path = relTargets.get(relId)
    if (path) {
      sheets.push({
        name: attrs.name || `Sheet${sheets.length + 1}`,
        path,
      })
    }
  }
  return sheets
}

function resolveXlsxTarget(target) {
  const normalized = normalizeZipPath(target)
  if (normalized.startsWith('xl/')) return normalized
  return normalizeZipPath(`xl/${normalized}`)
}

function extractWorksheetText(xml, sharedStrings) {
  const rows = []
  const rowRegex = /<row\b([^>]*)>([\s\S]*?)<\/row>/g
  for (const rowMatch of xml.matchAll(rowRegex)) {
    const rowAttrs = parseXmlAttributes(rowMatch[1])
    const cells = []
    const cellRegex = /<c\b([^>]*)>([\s\S]*?)<\/c>/g
    for (const cellMatch of rowMatch[2].matchAll(cellRegex)) {
      const attrs = parseXmlAttributes(cellMatch[1])
      const value = cellValue(cellMatch[2], attrs, sharedStrings)
      if (value) cells.push(`${attrs.r ?? ''}=${value}`)
    }
    if (cells.length) rows.push(`Row ${rowAttrs.r ?? rows.length + 1}: ${cells.join(' | ')}`)
  }
  return normalizeExtractedText(rows.join('\n'))
}

function cellValue(xml, attrs, sharedStrings) {
  if (attrs.t === 'inlineStr') return extractGenericXmlText(xml)

  const raw = firstXmlTagText(xml, 'v')
  if (attrs.t === 's') return sharedStrings[Number.parseInt(raw, 10)] ?? ''
  if (attrs.t === 'b') return raw === '1' ? 'TRUE' : raw === '0' ? 'FALSE' : raw
  if (raw) return decodeXmlEntities(raw)

  const formula = firstXmlTagText(xml, 'f')
  return formula ? `formula:${decodeXmlEntities(formula)}` : ''
}

function extractGenericXmlText(xml) {
  const parts = []
  const textRegex = /<(?:[A-Za-z_][\w.-]*:)?t\b[^>]*>([\s\S]*?)<\/(?:[A-Za-z_][\w.-]*:)?t>/g
  for (const match of xml.matchAll(textRegex)) {
    parts.push(decodeXmlEntities(stripXmlTags(match[1])))
  }
  if (parts.length) return normalizeExtractedText(parts.join(''))
  return normalizeExtractedText(decodeXmlEntities(stripXmlTags(xml)))
}

function firstXmlTagText(xml, tagName) {
  const regex = new RegExp(`<(?:[A-Za-z_][\\w.-]*:)?${tagName}\\b[^>]*>([\\s\\S]*?)<\\/(?:[A-Za-z_][\\w.-]*:)?${tagName}>`)
  return decodeXmlEntities(regex.exec(xml)?.[1] ?? '').trim()
}

function parseXmlAttributes(tagText) {
  const attrs = {}
  const regex = /([A-Za-z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')/g
  for (const match of String(tagText ?? '').matchAll(regex)) {
    attrs[match[1]] = decodeXmlEntities(match[2] ?? match[3] ?? '')
  }
  return attrs
}

function extractPdfText(buffer) {
  const warnings = []
  const source = buffer.toString('latin1')
  const streams = extractPdfStreams(source)
  const parts = []
  let failedCompressedStreams = 0

  for (const stream of streams) {
    const decoded = decodePdfStream(stream)
    if (!decoded) {
      failedCompressedStreams += 1
      continue
    }
    const text = extractPdfOperatorsText(decoded.toString('latin1'))
    if (text) parts.push(text)
  }

  if (!parts.length) {
    const fallback = extractPdfLiteralFallback(source)
    if (fallback) parts.push(fallback)
  }
  if (failedCompressedStreams && !parts.length) {
    warnings.push('Some compressed PDF streams could not be decoded.')
  }

  return {
    text: normalizeExtractedText(parts.join('\n')),
    warnings,
  }
}

function extractPdfStreams(source) {
  const streams = []
  const regex = /<<(.*?)>>\s*stream\r?\n?([\s\S]*?)\r?\n?endstream/g
  for (const match of source.matchAll(regex)) {
    streams.push({
      dictionary: match[1],
      data: Buffer.from(match[2], 'latin1'),
    })
  }
  return streams
}

function decodePdfStream(stream) {
  if (!/\/FlateDecode\b/.test(stream.dictionary)) return stream.data
  const variants = [
    stream.data,
    trimOneTrailingLineBreak(stream.data),
  ]
  for (const data of variants) {
    try {
      return inflateSync(data)
    } catch {
      try {
        return inflateRawSync(data)
      } catch {
        // Try the next byte variant.
      }
    }
  }
  return null
}

function trimOneTrailingLineBreak(buffer) {
  if (buffer.at(-2) === 13 && buffer.at(-1) === 10) return buffer.slice(0, -2)
  if (buffer.at(-1) === 10 || buffer.at(-1) === 13) return buffer.slice(0, -1)
  return buffer
}

function extractPdfOperatorsText(text) {
  const parts = []

  const arrayRegex = /\[((?:[^\][()]|\((?:\\.|[^\\)])*\)|<[\da-fA-F\s]+>)*)\]\s*TJ/g
  for (const match of text.matchAll(arrayRegex)) {
    const items = []
    for (const item of match[1].matchAll(/\((?:\\.|[^\\)])*\)|<[\da-fA-F\s]+>/g)) {
      items.push(decodePdfTextToken(item[0]))
    }
    const value = normalizeInlineText(items.join(''))
    if (value) parts.push(value)
  }

  const singleRegex = /(\((?:\\.|[^\\)])*\)|<[\da-fA-F\s]+>)\s*(?:Tj|'|")/g
  for (const match of text.matchAll(singleRegex)) {
    const value = normalizeInlineText(decodePdfTextToken(match[1]))
    if (value) parts.push(value)
  }

  return normalizeExtractedText(parts.join('\n'))
}

function extractPdfLiteralFallback(source) {
  const parts = []
  const literalRegex = /\((?:\\.|[^\\)]){3,}\)/g
  for (const match of source.matchAll(literalRegex)) {
    const value = normalizeInlineText(decodePdfLiteralString(match[0]))
    if (isReadableText(value)) parts.push(value)
  }
  return normalizeExtractedText(parts.join('\n'))
}

function decodePdfTextToken(token) {
  if (token.startsWith('(')) return decodePdfLiteralString(token)
  if (token.startsWith('<')) return decodePdfHexString(token)
  return ''
}

function decodePdfLiteralString(token) {
  let text = token.slice(1, -1)
  text = text.replace(/\\([0-7]{1,3}|[\s\S])/g, (match, escape) => {
    if (/^[0-7]+$/.test(escape)) return String.fromCharCode(Number.parseInt(escape, 8))
    switch (escape) {
      case 'n':
        return '\n'
      case 'r':
        return '\r'
      case 't':
        return '\t'
      case 'b':
        return '\b'
      case 'f':
        return '\f'
      case '\n':
      case '\r':
        return ''
      default:
        return escape
    }
  })
  const bytes = Buffer.from(text, 'latin1')
  return decodePdfBytes(bytes)
}

function decodePdfHexString(token) {
  const hex = token.slice(1, -1).replace(/\s+/g, '')
  if (!hex || hex.length < 2) return ''
  const padded = hex.length % 2 ? `${hex}0` : hex
  return decodePdfBytes(Buffer.from(padded, 'hex'))
}

function decodePdfBytes(bytes) {
  if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) {
    return decodeUtf16Be(bytes.slice(2))
  }
  if (looksLikeUtf16Be(bytes)) return decodeUtf16Be(bytes)
  return bytes.toString('utf8')
}

function looksLikeUtf16Be(bytes) {
  if (bytes.length < 4 || bytes.length % 2 !== 0) return false
  let asciiLowBytes = 0
  let highByteSignals = 0
  for (let index = 0; index < bytes.length; index += 2) {
    if (bytes[index] === 0 && bytes[index + 1] >= 32) asciiLowBytes += 1
    if (bytes[index] > 0 && bytes[index] < 0x30) highByteSignals += 1
  }
  const pairs = bytes.length / 2
  return asciiLowBytes / pairs > 0.6 || highByteSignals / pairs > 0.4
}

function decodeUtf16Be(bytes) {
  const chars = []
  for (let index = 0; index + 1 < bytes.length; index += 2) {
    chars.push(String.fromCharCode((bytes[index] << 8) | bytes[index + 1]))
  }
  return chars.join('')
}

function imageMetadata(buffer) {
  if (isPng(buffer)) return { image_type: 'png', ...pngDimensions(buffer) }
  if (isJpeg(buffer)) return { image_type: 'jpeg', ...jpegDimensions(buffer) }
  if (isWebp(buffer)) return { image_type: 'webp' }
  return { image_type: 'unknown' }
}

function isPng(buffer) {
  return buffer.length > 24 && buffer.compare(Buffer.from([0x89, 0x50, 0x4e, 0x47]), 0, 4, 0, 4) === 0
}

function isJpeg(buffer) {
  return buffer.length > 4 && buffer[0] === 0xff && buffer[1] === 0xd8
}

function isWebp(buffer) {
  return buffer.length > 12 && buffer.toString('ascii', 0, 4) === 'RIFF' && buffer.toString('ascii', 8, 12) === 'WEBP'
}

function pngDimensions(buffer) {
  if (!isPng(buffer)) return {}
  return {
    width: buffer.readUInt32BE(16),
    height: buffer.readUInt32BE(20),
  }
}

function jpegDimensions(buffer) {
  let offset = 2
  while (offset + 9 < buffer.length) {
    if (buffer[offset] !== 0xff) {
      offset += 1
      continue
    }
    const marker = buffer[offset + 1]
    const length = buffer.readUInt16BE(offset + 2)
    if (length < 2) break
    if (marker >= 0xc0 && marker <= 0xc3) {
      return {
        height: buffer.readUInt16BE(offset + 5),
        width: buffer.readUInt16BE(offset + 7),
      }
    }
    offset += 2 + length
  }
  return {}
}

function result({
  status = 'parsed',
  parser = '',
  sections = [],
  warnings = [],
  metadata = {},
} = {}) {
  return {
    status,
    parser,
    sections,
    warnings: warnings.filter(Boolean),
    metadata,
  }
}

function extensionOf(filename) {
  const match = String(filename ?? '').toLowerCase().match(/\.[^.]+$/)
  return match?.[0] ?? ''
}

function decodeText(content) {
  const buffer = Buffer.isBuffer(content) ? content : Buffer.from(content)
  return buffer.toString('utf8').replace(/^\uFEFF/, '')
}

function decodeXmlEntities(text) {
  return String(text ?? '')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&#x([0-9a-f]+);/gi, (_, hex) => String.fromCodePoint(Number.parseInt(hex, 16)))
    .replace(/&#(\d+);/g, (_, value) => String.fromCodePoint(Number.parseInt(value, 10)))
}

function stripXmlTags(text) {
  return String(text ?? '').replace(/<[^>]+>/g, '')
}

function normalizeExtractedText(text) {
  return String(text ?? '')
    .replace(/\u0000/g, '')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .split('\n')
    .map(line => normalizeInlineText(line))
    .filter(Boolean)
    .join('\n')
    .trim()
}

function normalizeInlineText(text) {
  return String(text ?? '').replace(/[ \t\f\v]+/g, ' ').trim()
}

function isReadableText(text) {
  const normalized = normalizeInlineText(text)
  if (normalized.length < 3) return false
  return /[\p{L}\p{N}\u4e00-\u9fff]/u.test(normalized)
}

function publicErrorText(error) {
  return String(error?.message ?? error ?? '').replace(/\s+/g, ' ').slice(0, 240)
}

function parserNameForExtension(extension) {
  if (extension === '.pdf') return 'pdf_text_layer'
  if (extension === '.docx') return 'docx_ooxml'
  if (extension === '.xlsx') return 'xlsx_ooxml'
  if (extension === '.xls') return 'legacy_xls'
  if (IMAGE_EXTENSIONS.has(extension)) return 'image_ocr'
  if (TEXT_EXTENSIONS.has(extension)) return 'plain_text'
  return ''
}

function shellQuote(value) {
  const text = String(value)
  if (process.platform === 'win32') return `"${text.replace(/"/g, '\\"')}"`
  return `'${text.replace(/'/g, "'\\''")}'`
}

function positive(value, fallback) {
  const number = Number.parseInt(value, 10)
  return Number.isFinite(number) && number > 0 ? number : fallback
}
