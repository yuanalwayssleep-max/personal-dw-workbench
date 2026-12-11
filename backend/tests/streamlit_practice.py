import streamlit as st
import streamlit as st
#设置页面配置项
st.set_page_config(
    page_title="Streamlit练习",
    page_icon="🧊",
    #布局
    layout="centered",
    #控制侧边栏的状态
    initial_sidebar_state="expanded",

    menu_items={
        'Get Help': 'https://www.extremelycoolapp.com/help', ##点击后会跳转对应网页
        'Report a bug': "https://www.extremelycoolapp.com/bug",
        'About': "# 这是庄园的streamlit入门程序"
    }
)
st.title("streamlit 大标题")
st.header("streamlit 一级标题")
st.subheader("streamlit 二级标题")
#段落
st.write("布偶猫像一团会走路的奶油云朵，毛发蓬松柔软，浅浅的底色衬着耳尖、脸颊和尾巴上的深色，像被轻轻晕染过。")
st.write("最惹人喜欢的是那双湛蓝的眼睛，清澈又无辜，歪头看你时，总让人忍不住放轻声音。")
st.write("它迈着轻巧的步子靠近，把毛茸茸的脑袋往你手心一蹭，再慢悠悠地躺下，露出软乎乎的肚皮，仿佛今天最重要的事，就是陪你把日子过得慵懒又温柔。")
#图片
st.image("/Users/cocoon/Documents/拼豆图纸/兔子老师/红黑.png")
#音频
#st.audio()
#视频
#st.video()
#logo
st.logo("/Users/cocoon/Documents/拼豆图纸/兔子老师/红黑.png")
#表格
student_date = {
    "姓名": ["张三","李四","王武","刘明"],
    "年龄": [45, 45, 55,44],
}
st.table(student_date)
#文本输入框
name = st.text_input("请输入一个名字:")
st.write(f"您输入的名字是:{name}")
#密码输入框
name = st.text_input("请输入一个密码:",type="password")
st.write(f"您输入的密码是:{name}")

#单选按钮
gender = st.radio("请选择您的性别",["男","女","未知"],index=2)
st.write(f"您的性别:{gender}")