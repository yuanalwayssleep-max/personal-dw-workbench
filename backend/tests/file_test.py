# 读取文件
import json

with open("resource/gushi.txt",'r',encoding="utf-8") as f:
    for item in f.readlines():
        print(item)

user ={
    "name":"gushi2.txt",
    "age": 18
}
with open("resource/user.json",'w',encoding="utf-8") as w:
    w.write(json.dumps(user, ensure_ascii=False, indent=2))

with open("resource/user.json",'r',encoding="utf-8") as r:
    print(type(json.loads(r.read())))
