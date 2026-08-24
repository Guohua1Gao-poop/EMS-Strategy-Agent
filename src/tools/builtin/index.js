import { calculatorTool } from './calculator.js'
import { listFilesTool } from './listFiles.js'
import { readFileTool } from './readFile.js'
import { writeFileTool } from './writeFile.js'
import { editFileTool } from './editFile.js'
import { shellTool } from './shell.js'
import { todoWriteTool } from './todoWrite.js'
import { planModeTool } from './planMode.js'

export function createBuiltinTools() {
  return [
    calculatorTool,
    listFilesTool,
    readFileTool,
    writeFileTool,
    editFileTool,
    shellTool,
    todoWriteTool,
    planModeTool,
  ]
}

