#!/bin/zsh
cd "$(dirname "$0")" || exit 1
/usr/bin/python3 -B sync_aliyun.py
read -r "?按回车关闭…"
