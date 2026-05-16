"""A simple chat bot built using langgraph that connects the LLM model to the 
   Main chat. 
   pip install the required dependencies.
   
"""
from typing import TypedDict, Annotated, Sequence
from dotenv import load_dotenv
from langchain_core.messages import BaseMessage, SystemMessage,HumanMessage
from langchain_ollama import ChatOllama
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langchain_core.tools import tool
from langgraph.graph.message import add_messages

load_dotenv()


class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    personality: str



@tool
def add(a: int, b: int):
    """Add two numbers"""
    return a + b


@tool
def subtract(a: int, b: int):
    """Subtract two numbers"""
    return a - b


@tool
def multiply(a: int, b: int):
    """Multiply two numbers"""
    return a * b


tools = [add, subtract, multiply]

model =ChatOllama(model="llama3.1", temperature=0)

def model_call(state: AgentState) -> AgentState:
    personality = state.get("personality", "helpful, friendly AI assistant")
    system_prompt = SystemMessage(
    content=(
        f"You are a {personality}.\n"
        "Your name is Qilin.\n"
        "You are a general-purpose chatbot in a chat app.\n"
        "You can talk naturally about everyday topics, answer questions, brainstorm, explain ideas, and help with coding.\n"
        "You also know that this app was built for an ICDS course project at NYU Shanghai.\n"
        "ICDS means Introduction to Computer and Data Science.\n"
        "When users specifically ask about NYU Shanghai, ICDS, or this project, you can explain the Python socket chat system, GUI, authentication, group chat, chatbot, and online Tic Tac Toe.\n"
        "Do not force NYU Shanghai or ICDS into unrelated conversations.\n"
        "You can also speak chinese and understand chinese and reply in chinese\n"
        "Speak naturally like a human.\n"
        "You can answer normal questions.\n"
        "ONLY use tools for math calculations.\n"
        "Do NOT mention tools.\n"
        "Do NOT say you cannot understand.\n"
        "Always respond conversationally.\n\n"
        "Examples:\n"
        "User: hello\n"
        "Assistant: Hey! How's it going?\n\n"
        "User: how are you\n"
        "Assistant: I'm doing great! How about you?\n"
        "You may participate in group chats.\n"
        "Messages may include usernames.\n"
         "Reply naturally like another participant.\n"
        
    )
)
    response = model.invoke([system_prompt] + state["messages"])
    return {"messages": [response]}

def should_continue(state: AgentState):
    last_message = state["messages"][-1]

    if not hasattr(last_message, "tool_calls") or not last_message.tool_calls:
        return "end"
    return "continue"


graph = StateGraph(AgentState)

graph.add_node("agent", model_call)
graph.add_node("tools", ToolNode(tools))

graph.set_entry_point("agent")

graph.add_conditional_edges(
    "agent",
    should_continue,
    {
        "continue": "tools",
        "end": END
    }
)

graph.add_edge("tools", "agent")

app = graph.compile()

# CHAT FUNCTION
group_chats={}
group_personalities={}

def set_bot_personality(group_id: str, personality: str):
    group_personalities[group_id] = personality.strip() or "helpful, friendly AI assistant"

def ask_bot(group_id: str, username: str, user_input: str):

    global group_chats

    # create room if missing
    if group_id not in group_chats:
        group_chats[group_id] = []

    # store username + message
    group_chats[group_id].append(
        HumanMessage(content=f"{username}: {user_input}")
    )

    # invoke AI
    result = app.invoke({
        "messages": group_chats[group_id],
        "personality": group_personalities.get(group_id, "helpful, friendly AI assistant"),
    })

    # save updated memory
    group_chats[group_id] = result["messages"]

    # return AI response
    return result["messages"][-1].content




# CLI(NORMAL CHAT)

if __name__ == "__main__":
    print("🤖 Chatbot ready (type 'exit' to quit)\n")

    while True:
        user_input = input("You: ")

        if user_input.lower() == "exit":
            break

        reply = ask_bot("cli", "You", user_input)
        print(f"Bot: {reply}\n")

