export class IntentParser {
  parse(input, session) {
    const text = input.toLowerCase()
    const needsFiles =
      /file|read|目录|文件|列出|查看|inspect|list|dir|readme|代码|源码/.test(text)
    const needsWrite = /write|create|edit|修改|创建|写入|保存|生成文件/.test(text)
    const needsCalculation = /计算|calculate|math|\d+\s*[-+*/]/.test(text)
    const wantsPlan = /plan|规划|方案|设计/.test(text)
    const wantsReplanDemo = /replan demo|失败|重规划/.test(text)
    const multiStep =
      /然后|并且|再|同时|and then|then|,/.test(text) ||
      [needsFiles, needsWrite, needsCalculation].filter(Boolean).length > 1

    let kind = 'conversation'
    if (needsWrite) kind = 'implementation'
    else if (needsFiles) kind = 'inspection'
    else if (needsCalculation) kind = 'calculation'
    else if (wantsPlan) kind = 'planning'

    return {
      kind,
      goal: input,
      needsTools: needsFiles || needsWrite || needsCalculation || wantsReplanDemo,
      needsPlanning: wantsPlan || multiStep || needsWrite,
      needsFiles,
      needsWrite,
      needsCalculation,
      wantsReplanDemo,
      multiStep,
      constraints: [
        'use workspace-safe tools',
        'feed tool results back before final output',
        'replan after tool failure',
      ],
      context: {
        previousMessages: session.messages.length,
        activeTodos: session.todos.filter(todo => todo.status !== 'completed').length,
      },
    }
  }
}

