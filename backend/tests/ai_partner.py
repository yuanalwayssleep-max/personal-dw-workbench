import keyword
import os
from platform import system
from pyexpat.errors import messages
from openai import OpenAI
import streamlit as st
from openai.types.containers import file_list_response
import json
from datetime import datetime

from streamlit.runtime.state import session_state

session_name = datetime.now().strftime("%Y_%m_%d_%H:%M:%S")
#设置页面配置项
st.set_page_config(
    page_title="AI智能伙伴",
    page_icon="🐈️",
    #布局
    layout="wide",
    #控制侧边栏的状态
    initial_sidebar_state="expanded",
)
st.logo("backend/tests/resource/logo.png")
#初始化聊天信息缓存
if "messages" not in st.session_state:
    st.session_state.messages = []
if "nick_name" not in st.session_state:
    st.session_state.nick_name = "阿丽塔"
if "nature" not in st.session_state:
    st.session_state.nature = "活泼开朗的小女孩"
#会话名称
if "current_session" not in st.session_state:
    st.session_state.current_session = session_name
#保存会话信息
def save_session():
    if st.session_state.current_session:
        session_data = {
            "nick_name": st.session_state.nick_name,
            "nature": st.session_state.nature,
            "messages": st.session_state.messages
        }
        if not os.path.exists("backend/tests/resource/session"):
            os.makedirs("backend/tests/resource/session")
        with open(f"backend/tests/resource/session/{st.session_state.current_session}.json", "w", encoding="utf-8") as f:
            json.dump(session_data, f, ensure_ascii=False, indent=4)
#加载所有会话列表
def load_sessions():
    session_list = []
    if os.path.exists("backend/tests/resource/session"):
        for filename in os.listdir("backend/tests/resource/session"):
            if filename.endswith(".json"):
                session_list.append(filename[:-5])
    session_list.sort(reverse=True)
    return session_list
#加载指定会话数据
def load_session(session_name):
   try:
      if os.path.exists(f"backend/tests/resource/session/{session_name}.json"):
          with open(f"backend/tests/resource/session/{session_name}.json", "r", encoding="utf-8") as f:
               session_data = json.load(f)
               st.session_state.messages = session_data["messages"]
               st.session_state.nick_name = session_data["nick_name"]
               st.session_state.nature = session_data["nature"]
               st.session_state.current_session = session_name
   except Exception:
       st.error("加载会话信息失败")
#大标题
st.title("AI智能伙伴")

#侧边栏管理               with是streamlit侧边栏的上下文管理器
with st.sidebar:
    #会话管理
    st.subheader("AI控制面板")
    if st.button("新建会话",width="stretch",icon="✍️"):
        #保存当前会话信息
        save_session()
        #新建会话信息
        if st.session_state.messages:# 如果有消息才会新建
            st.session_state.messages = []
            st.session_state.current_session = session_name
            save_session()
    #会话历史
    st.write("会话历史")
    session_list = load_sessions()
    for session in session_list:
        col1,col2 = st.columns([4,1])
        with col1:
            #
            type = "primary" if session == st.session_state.current_session else "secondary"
            #加载会话信息
            if col1.button(session, width="stretch", icon="", key=f"{session}_load", type=type):
                load_session(session)
                st.rerun()#重新运行页面
            #删除会话信息
        with col2:
             if col2.button(" ", width="stretch", icon="🗑️", key=f"{session}_del"):
                os.remove(f"backend/tests/resource/session/{session}.json")
                if session == st.session_state.current_session:#如果删除的是当前会话 需要进行会话清空
                    st.session_state.messages = []
                    st.session_state.current_session = session_name
                st.rerun()#重新运行页面
    #分割线
    st.divider()
    #伙伴信息
    st.subheader("伙伴信息")
    #昵称输入框
    nick_name = st.text_input("伙伴昵称",placeholder="请输入伙伴昵称",value=st.session_state.nick_name)
    if nick_name:
        st.session_state.nick_name = nick_name
    #性格输入框
    nature = st.text_area("伙伴性格",placeholder="请输入伙伴性格",value=st.session_state.nature)
    if nature:
        st.session_state.nature = nature

#会话互动
client = OpenAI(api_key=os.environ.get('DEEPSEEK_API_KEY'),base_url="https://api.deepseek.com")
system_prompt =  f"""你是一个ai智能伙伴 你的名字是{st.session_state.nick_name}
          规则：
             1.匹配用户的语言
             2.常用一些可爱的emoji
             3.回复口语化，像是在微信聊天的时候一样
          性格：
             {st.session_state.nature}.
"""

#展示聊天信息
st.text(f"会话名称：{st.session_state.current_session}")
for item in st.session_state.messages:
    st.chat_message(item["role"]).write(item["content"])#聊天消息输入框
user_prompt = st.chat_input("请输入您的提示词")
if user_prompt:
    st.chat_message("user").write(user_prompt)
    st.session_state.messages.append({"role": "user", "content": user_prompt})
    print("--------------开始调用大模型--------------")
    #掉用大模型
    response = client.chat.completions.create(
        model="deepseek-flash",
        messages=[
            {"role": "system", "content": system_prompt},
            *st.session_state.messages #解包聊天信息
        ],
        reasoning_effort="high",
        extra_body={"thinking": {"type": "enabled"}},
        stream = True
    )
    print("--------------调用大模型结束--------------")
    #处理响应数据
    response_message = st.empty()
    full_res = ""
    for item in response:
        if item.choices[0].delta.content:
            full_res += item.choices[0].delta.content
            response_message.chat_message("assistant").write(full_res)
#保存聊天信息
    st.session_state.messages.append({"role": "assistant", "content": full_res})
    save_session()
