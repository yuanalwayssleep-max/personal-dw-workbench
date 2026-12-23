"""沙箱管理和任务执行共用的远端 Compose 目录与配置校验。"""
# 只操作已知文件，不递归删除目录。独立项目名与配置摘要共同防止误操作。
PREAMBLE = """
set -eu
umask 077
cd "$HOME"
for dir in workbench sandboxes; do
    test ! -L "$dir" || exit 41
    mkdir -p "$dir"
    cd "$dir"
done
test ! -L "$project" || exit 41
compose() { docker compose -p "$project" --env-file .env -f compose.yaml "$@"; }
"""
CHECK = """
test -d "$project" || exit 42
cd "$project"
test ! -L compose.yaml && test -f compose.yaml && test ! -L .env && test -f .env || exit 41
test "$(sha256sum compose.yaml | cut -d ' ' -f1)" = "$expected" || exit 41
"""
