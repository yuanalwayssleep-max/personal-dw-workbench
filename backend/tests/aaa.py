class Student:
    def __init__(self, name: str,yw_score: int,sx_score:int,yy_score:int):
        self.name = name
        self.yw_score = yw_score ##语文成绩
        self.sx_score = sx_score##数学成绩
        self.yy_score = yy_score ##英语成绩
    def __str__(self):
        return f"姓名:{self.name}的语文成绩:{self.yw_score}|数学成绩:{self.sx_score}|英语成绩:{self.yy_score}"
    #修改成绩
    def update_score(self,yw_score=None,sx_score=None,yy_score=None):
        if yw_score is not None:
             self.yw_score = yw_score
        if sx_score is not None:
            self.sx_score = sx_score
        if yy_score is not None:
            self.yy_score = yy_score
        print(f"{self.name}的成绩修改完成")

class EduMage:

    def __init__(self):
        self.students_list = [] #列表
    #添加学生成绩
    def add_student(self):
        name = input('请输入学生姓名: ')
        for item in self.students_list:
            if item.name == name:
                print(f"{name}已存在，请使用修改功能")
                return
        yw_score = int(input('请输入学生语文成绩: '))
        sx_score = int(input('请输入学生数学成绩: '))
        yy_score = int(input('请输入学生英语成绩: '))
        stu = Student(name, yw_score, sx_score, yy_score)
        self.students_list.append(stu)
        print(f"{name}的成绩添加完成")

    #修改学生成绩
    def update_score(self):
        name = input('请输入学生姓名：')
        for item in self.students_list:
            if item.name == name:
                 yw_score = int(input('请输入学生语文成绩: '))
                 sx_score = int(input('请输入学生数学成绩: '))
                 yy_score = int(input('请输入学生英语成绩: '))
                 item.update_score(yw_score,sx_score,yy_score)
                 return
        print(f"{name}不存在！！")
    #删除学生成绩
    def del_score(self):
        name = input('请输入学生姓名：')
        for item in self.students_list:
            if item.name == name:
                self.students_list.remove(item)
                print(f"{name}的成绩已删除")
                return
        else:
            print(f"{name}学生不存在！！")
    #查询指定学生成绩
    def get_score(self):
        name = input('请输入学生姓名：')
        for item in self.students_list:
            if item.name == name:
                print(item)
                return
        print(f"{name}学生不存在！！")
    #展示所有学生成绩
    def desc_score(self):
        for item in self.students_list:
            print(item)
    def run(self):
        while True:
            print("-----------------------------------------------------------------------------------")
            print("欢迎使用教务管理系统")
            print("1. 添加学生成绩 2. 修改学生成绩 3. 删除学生成绩 4. 查询学生成绩 5. 展示所有成绩 6. 退出教务系统")
            print("-----------------------------------------------------------------------------------")
            a = input("请选择操作(1~6):").strip()
            match a:
                case "1":
                    self.add_student()
                case "2":
                    self.update_score()
                case "3":
                    self.del_score()
                case "4":
                    self.get_score()
                case "5":
                    self.desc_score()
                case "6":
                    print("Bye~")
                    break
                case _:
                    pass


#
# Please install OpenAI SDK first: `pip3 install openai`
import os
from openai import OpenAI
##创建客户端
client = OpenAI(api_key=os.environ.get('DEEPSEEK_API_KEY'),base_url="https://api.deepseek.com",)
##客户端发起交互
response = client.chat.completions.create(
    model="deepseek-flash",
    messages=[
        {"role": "system", "content": "你是一个data 助理"},
        {"role": "user", "content": "你好"},
    ],
    stream=False,
    reasoning_effort="high",
    extra_body={"thinking": {"type": "enabled"}},
)
#输出大模型返回的结果
print(response.choices[0].message.content)





