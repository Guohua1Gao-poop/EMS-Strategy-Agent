import json
import sys

from rag_expert_library.rag_retriever import ExpertRetriever


def _setup_console() -> None:
    for stream_name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")


def main() -> None:
    _setup_console()
    retriever = ExpertRetriever()
    print("RAG 专家库交互测试入口")
    print("这个入口用于模拟 agent 在调用工具前的判断过程。")
    print("你输入自然语言问题，它会返回推荐工具、参数、缺失参数和可复制的调用 JSON。")
    print("示例输入：SOC是多少 / 查询某时间段内SOC变化 / 如何查看设备信息 / 查看操作日志")
    print("输入 exit 退出。")

    while True:
        question = input("\n请输入问题: ").strip()
        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            break

        result = retriever.ask(question)
        data = result.to_dict()
        print("\n================ Agent 调用建议 ================")
        print(f"用户输入: {data['question']}")
        print(f"推荐工具: {data['recommended_tool']}")
        print(f"建议参数: {json.dumps(data['suggested_args'], ensure_ascii=False)}")
        print(f"缺少参数: {json.dumps(data['missing_args'], ensure_ascii=False)}")
        print(f"中文说明: {data['explanation_zh']}")
        print(f"English Explanation: {data['explanation_en']}")

        print("\n模拟 agent 的工具调用顺序:")
        for index, step in enumerate(data["agent_steps"], start=1):
            print(f"{index}. {step}")

        print("\n可直接复制的工具请求:")
        if data["tool_request"]:
            print(json.dumps(data["tool_request"], ensure_ascii=False, indent=2))
        else:
            print("当前还无法构造工具请求，请先补充更明确的问题。")

        print("\n匹配到的知识条目:")
        for item in data["matched_docs"]:
            print(f"- {item['doc_id']}: {item['title_zh']} / {item['title_en']}")
            if item.get("example_request"):
                print(f"  example_request: {json.dumps(item['example_request'], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
