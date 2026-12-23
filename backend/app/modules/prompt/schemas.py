"""提示词管理排序和写入契约，编号、分类名、创建信息均由服务端填充。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PromptSort = Literal['created_desc', 'id_asc']


class PromptWrite(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, hide_input_in_errors=True)

    catL1Id: str = Field(min_length=1, max_length=64)
    catL2Id: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=5000)

    @field_validator('content')
    @classmethod
    def valid_content(cls, value):
        if '\0' in value:
            raise ValueError('提示词内容不能包含空字符')
        return value


def validation_fields(errors):
    """返回表单字段提示，避免响应里带出原始提示词或未声明的请求内容。"""
    labels = {
        'catL1Id': '请选择一级分类', 'catL2Id': '请选择二级分类',
        'level': '分类层级只能为 1 或 2', 'parentId': '请选择一级分类',
        'pageNo': '页码必须为正整数', 'pageSize': '每页条数应为 1 到 100',
        'id': '提示词编号无效', 'sort': '提示词排序方式无效',
    }
    fields = {}
    for item in errors:
        key = item['loc'][-1]
        kind = item['type']
        if key == 'content':
            message = {
                'string_too_short': '提示词内容不能为空' if item.get('input') else '请填写提示词内容',
                'string_too_long': '提示词内容超过 5000 字符',
                'value_error': '提示词内容不能包含空字符',
            }.get(kind, '请填写提示词内容')
        elif key in labels and kind != 'extra_forbidden':
            message = labels[key]
        else:
            key, message = 'body', '请检查请求字段'
        fields[key] = message
    return fields
