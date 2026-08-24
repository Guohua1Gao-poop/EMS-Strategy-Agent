import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { basename, extname, join, resolve } from 'node:path'
import { randomUUID } from 'node:crypto'
import { parseAttachment, SUPPORTED_EXTENSIONS } from './parsers.js'

export class AttachmentService {
  constructor(settings, { workspace = process.cwd() } = {}) {
    this.settings = settings
    this.baseDir = resolve(workspace, settings.attachmentStorageDir)
    this.originalsDir = join(this.baseDir, 'originals')
    this.parsedDir = join(this.baseDir, 'parsed')
  }

  async saveContent({ filename, contentType = '', content }) {
    await mkdir(this.originalsDir, { recursive: true })
    await mkdir(this.parsedDir, { recursive: true })
    const safeName = safeFilename(filename)
    const extension = extname(safeName).toLowerCase()
    const buffer = Buffer.isBuffer(content) ? content : Buffer.from(content)

    if (!SUPPORTED_EXTENSIONS.has(extension)) {
      return {
        attachment_id: '',
        filename: safeName,
        content_type: contentType,
        size_bytes: buffer.length,
        status: 'unsupported_type',
        parser: '',
        parser_metadata: {},
        chunk_count: 0,
        warnings: [`Unsupported attachment type: ${extension || 'unknown'}`],
        created_at: '',
      }
    }
    if (buffer.length > this.settings.attachmentMaxBytes) {
      return {
        attachment_id: '',
        filename: safeName,
        content_type: contentType,
        size_bytes: buffer.length,
        status: 'too_large',
        parser: '',
        parser_metadata: {},
        chunk_count: 0,
        warnings: [`Attachment exceeds ${this.settings.attachmentMaxBytes} bytes.`],
        created_at: '',
      }
    }

    const attachmentId = `att_${randomUUID().replaceAll('-', '').slice(0, 16)}`
    const originalPath = join(this.originalsDir, `${attachmentId}${extension}`)
    await writeFile(originalPath, buffer)

    const parsed = await parseAttachment(safeName, buffer, {
      originalPath,
      ocrCommand: this.settings.attachmentOcrCommand,
      ocrTimeoutMs: this.settings.attachmentOcrTimeoutMs,
    })
    const { sections = [], warnings = [] } = parsed
    const chunks = chunkSections({
      sections,
      attachmentId,
      maxChars: this.settings.attachmentChunkChars,
    })
    const allWarnings = [...warnings]
    if (!chunks.length && !allWarnings.length) {
      allWarnings.push('No readable text was extracted from the attachment.')
    }
    const metadata = {
      attachment_id: attachmentId,
      filename: safeName,
      content_type: contentType,
      size_bytes: buffer.length,
      status: attachmentStatus({
        chunks,
        parseStatus: parsed.status,
        warnings: allWarnings,
      }),
      parser: parsed.parser ?? '',
      parser_metadata: parsed.metadata ?? {},
      warnings: allWarnings,
      created_at: new Date().toISOString(),
      original_path: originalPath,
      chunks,
    }
    await writeFile(this.metadataPath(attachmentId), JSON.stringify(metadata, null, 2), 'utf8')
    return infoFromMetadata(metadata)
  }

  async getInfo(attachmentId) {
    const metadata = await this.loadMetadata(attachmentId)
    return metadata ? infoFromMetadata(metadata) : null
  }

  async delete(attachmentId) {
    const metadata = await this.loadMetadata(attachmentId)
    if (!metadata) return false
    if (metadata.original_path && existsSync(metadata.original_path)) {
      await rm(metadata.original_path, { force: true })
    }
    await rm(this.metadataPath(attachmentId), { force: true })
    return true
  }

  async retrieve({ attachmentIds = [], query = '', topK }) {
    const limit = topK || this.settings.attachmentContextTopK
    const terms = queryTerms(query)
    const scored = []
    const fallback = []

    for (const attachmentId of attachmentIds) {
      const metadata = await this.loadMetadata(attachmentId)
      if (!metadata || !['parsed', 'partial_success'].includes(metadata.status)) continue
      for (const chunk of metadata.chunks ?? []) {
        const reference = {
          attachment_id: metadata.attachment_id,
          filename: metadata.filename,
          chunk_id: chunk.chunk_id,
          location: chunk.location ?? null,
          snippet: String(chunk.text ?? '').slice(0, 900),
          score: 0,
        }
        fallback.push(reference)
        const score = scoreText(chunk.text ?? '', terms)
        if (score > 0) {
          reference.score = score
          scored.push(reference)
        }
      }
    }

    if (scored.length) {
      return scored.sort((a, b) => b.score - a.score).slice(0, limit)
    }
    return fallback.slice(0, limit)
  }

  formatContext(references) {
    if (!references?.length) return ''
    const lines = [
      '已上传附件检索上下文：',
      '回答涉及附件内容时，请优先依据以下片段，并在证据中引用附件文件名、位置和 chunk_id。',
    ]
    references.forEach((reference, index) => {
      const location = reference.location ? `，${reference.location}` : ''
      lines.push('', `[Attachment ${index + 1}] ${reference.filename}${location}，${reference.chunk_id}`, reference.snippet)
    })
    return lines.join('\n')
  }

  metadataPath(attachmentId) {
    return join(this.parsedDir, `${attachmentId}.json`)
  }

  async loadMetadata(attachmentId) {
    if (!/^att_[a-f0-9]{16}$/.test(String(attachmentId ?? ''))) return null
    const path = this.metadataPath(attachmentId)
    if (!existsSync(path)) return null
    try {
      return JSON.parse(await readFile(path, 'utf8'))
    } catch {
      return null
    }
  }
}

function chunkSections({ sections, attachmentId, maxChars }) {
  const chunks = []
  const size = Math.max(500, Number.parseInt(maxChars, 10) || 1200)
  const overlap = Math.min(160, Math.floor(size / 5))
  sections.forEach((section, sectionIndex) => {
    const text = normalizeText(section.text)
    let start = 0
    let part = 1
    while (start < text.length) {
      const end = Math.min(text.length, start + size)
      const chunkText = text.slice(start, end).trim()
      if (chunkText) {
        chunks.push({
          chunk_id: `${attachmentId}_s${sectionIndex + 1}_c${part}`,
          text: chunkText,
          location: section.location ?? null,
        })
      }
      if (end === text.length) break
      start = Math.max(0, end - overlap)
      part += 1
    }
  })
  return chunks
}

function normalizeText(text) {
  return String(text ?? '')
    .split(/\r?\n/)
    .map(line => line.trim().replace(/\s+/g, ' '))
    .filter(Boolean)
    .join('\n')
    .trim()
}

function queryTerms(query) {
  const rawTerms = String(query ?? '').toLowerCase().match(/[A-Za-z0-9_]+|[\u4e00-\u9fff]+/g) ?? []
  const terms = []
  for (const term of rawTerms) {
    if (term.length < 2) continue
    terms.push(term)
    if (/^[\u4e00-\u9fff]+$/.test(term) && term.length > 2) {
      for (let index = 0; index < term.length - 1; index++) {
        terms.push(term.slice(index, index + 2))
      }
    }
  }
  return [...new Set(terms)].slice(0, 80)
}

function scoreText(text, terms) {
  if (!terms.length) return 0
  const haystack = String(text ?? '').toLowerCase()
  let score = 0
  for (const term of terms) {
    const count = haystack.split(term).length - 1
    if (count) score += count * Math.max(1, Math.min(term.length, 8) / 2)
  }
  return score
}

function safeFilename(filename) {
  const name = basename(String(filename ?? 'attachment')).trim()
  return name || 'attachment'
}

function infoFromMetadata(metadata) {
  return {
    attachment_id: metadata.attachment_id ?? '',
    filename: metadata.filename ?? '',
    content_type: metadata.content_type ?? '',
    size_bytes: Number(metadata.size_bytes ?? 0),
    status: metadata.status ?? 'failed',
    parser: metadata.parser ?? '',
    parser_metadata: metadata.parser_metadata ?? {},
    chunk_count: (metadata.chunks ?? []).length,
    warnings: metadata.warnings ?? [],
    created_at: metadata.created_at ?? '',
  }
}

function attachmentStatus({ chunks, parseStatus, warnings }) {
  if (chunks.length) {
    return warnings?.length ? 'partial_success' : 'parsed'
  }
  if (parseStatus && parseStatus !== 'parsed') return parseStatus
  return 'empty_text'
}
