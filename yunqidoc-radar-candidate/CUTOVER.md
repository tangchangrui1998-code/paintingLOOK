# 分阶段操作单 · 尚未上线

下面是将来得到明确授权后供管理员和 Mac 用户逐步执行的操作。本次仅执行了本地预览、离线审计与模拟测试。服务端环境、实际路径、旧项目的服务和数据依赖均未检查。以下以独立 Nginx HTTPS 虚拟主机为例，若为面板、容器、其他服务器、共享配置或符号链接，必须采用该环境的版本化发布和回滚流程，不能照套命令。

## 1. 先保留旧站，保持域名现状

1. 确认 yunqidoc.xyz 及别名、HTTP 重定向、证书续签、CDN、缓存、服务工作线程、登录 Cookie、旧站根目录、反向代理、后台服务、定时任务、上传文件和数据库。旧域可能仍有控制该域的 service worker，须先确定缓存和访客会话的隔离方案。不要把看板放入旧根目录，不要关闭旧后端、清空文件或改 DNS。
2. 对旧站代码、用户上传、持久卷和数据库做一致性备份，记录恢复点，在隔离位置验证恢复。保留旧配置及所引用的 include，保护备份权限，记录站点原有响应。数据库类型与路径未核实，不能猜测备份命令。回滚默认只切流量，不覆盖活跃数据库。
3. 仅当 VHOST 是该域名独占的真实普通文件、启用目录只加载特定后缀、无配置生成器且管理员可执行 nginx 和 systemctl 时，才可在服务器 Bash 会话设置 VHOST 为已核实的绝对路径。以下命令要求已有 sudo 权限，仅管理人员使用。备份在非 Web、非配置扫描目录。任一步失败即停。

```bash
: "${VHOST:?Set the verified absolute vhost path first}"
sudo nginx -t &&
sudo test -f "$VHOST" && sudo test ! -L "$VHOST" &&
BACKUP=$(sudo mktemp -d /var/backups/yunqidoc.XXXXXXXX) &&
sudo cp -p -- "$VHOST" "$BACKUP/original.conf" &&
sudo cmp -s "$VHOST" "$BACKUP/original.conf" &&
printf 'Rollback directory %s\n' "$BACKUP"
```

记录 VHOST 与 BACKUP 的实际值。管理员还须保存依赖配置，以上命令仅备份独立站点文件。确认旧站可恢复后再继续。

## 2. 服务端独立目标与最小权限

由管理员另行准备，不提供或索取秘密。下列为候选要求，路径是新目录约定。已有同名目录或文件先停下核对。

| chroot 内路径 | 服务器示例路径 | 要求 |
| --- | --- | --- |
| / | /srv/yunqidoc-radar | 与旧站隔离，根及祖先由 root 管理，登录用户不可写 |
| /RADAR_TARGET | /srv/yunqidoc-radar/RADAR_TARGET | root 持有的普通文件，0444，内容为 `yunqidoc.xyz radar-v1` 加一个 LF，无 BOM。只是防误投标记 |
| /incoming | /srv/yunqidoc-radar/incoming | 同一文件系统，受限账号持有，专用读取组，建议 2700，绝不映射到 Web |
| /www | /srv/yunqidoc-radar/www | 受限账号持有，和 incoming 同组，建议 2750。初始为空，仅 /www/index.html 经 HTTPS 提供 |

- 专用账号仅 internal-sftp、强制 chroot、无 shell、sudo、终端、转发及旧站、证书、数据库权限。只有该账号写 incoming、www。Web 进程仅能遍历及读取 www，临时文件继承的组必须使 0640 成品可读。检查 ACL、SELinux 和 quota，确保重命名后安全上下文仍允许 Web 读取。
- 需 SFTP v3，允许 lstat、独占创建、open/read/write/close、fsetstat、fsync@openssh.com 和 posix-rename@openssh.com 两个版本 1 扩展。incoming 与 www 禁止符号链接和跨挂载点。原子替换需目标目录写权限，单靠普通目录权限无法禁止账号删除目录内自己的文件。隔离目录和备份不可省略。
- 现有 SSH 别名必须仅复用已审查的网络路径，含端口、跳点和代理。管理员须独立验证目标及各跳点的主机指纹已受信任，确认无不安全的 HostKeyAlias、KnownHostsCommand、Match exec、共享管理员身份或代理命令副作用。已有身份必须适合独立账号，并能在非交互、IdentitiesOnly=yes 下使用。若别名仅能用原管理员身份，停止，先另行解决受限接入。不要将密码、密钥或云凭据写入 JSON。
- 将 `nginx.locations.example` 仅作为**候选副本**的路由参考。移除副本中旧应用的代理、脚本、别名、正则和兜底路由。保留正确的证书、必要安全头、HTTP 跳转和 ACME 续期路径。样例两个入口均默认拒绝访问。管理员需在两个入口应用同等有效的私有访问策略，验证真实客户端地址、代理信任链及源站直连，确认未授权请求读不到正文。不要直接放开全网。启用 private, no-store 并关闭 CDN 缓存和脚本改写，避免 CSP 哈希失效。校验 HTTPS 域名、别名以及旧静态资源和 API 路径均无绕过。

## 3. Mac 本地人工审核与首次传输

下面的 preview 从本机快照重建私有 preview.html，覆盖原预览。audit 仅读最终文件并在内存重建比对，不会批准或连接服务器。任一命令失败都不要沿用旧摘要。

```sh
cd /Users/tangchangrui/paintingPC/yunqidoc-radar-candidate
/usr/bin/python3 -B publish.py preview --profile dashboard &&
/usr/bin/python3 -B publish.py audit &&
/usr/bin/shasum -a 256 preview.html
```

检查预览及内嵌数据中的内部分析、原始摘要、渠道与小样本。剩余风险不可接受就停止。没有 destination.json 时才使用下面的命令。若本机已有副本，请以后在得到授权时对照新版七个键人工迁移，保留其他草稿。程序只读取 destination.json，未指定或缺少 identity_file 时不允许连接。

```sh
test ! -e destination.json && cp -n destination.example.json destination.json && chmod 600 destination.json
```

正式操作前核准以下七个键。当前仅有模板适配，未检查或修改已有本机配置副本。

| 键 | 手动批准首版时的值 |
| --- | --- |
| `enabled` | 保持 false，获准首传且新站目录未对外服务时才改 true |
| `ssh_alias` | `codex-ecs-chengdu` |
| `restricted_user` | `radar-sync` |
| `identity_file` | 该受限账号已有专用身份文件的绝对路径。示例留空。不填写文件内容，不使用 ~、环境变量、空格、% 转义、.. 或 .pub 路径 |
| `profile` | `dashboard` |
| `automatic_dashboard` | `false` |
| `approved_sha256` | 人工核准的当前 preview.html 完整 SHA-256，小写 64 位。空值或不一致会阻止首传 |

SSH 传输前会把明确的 `-i` 和 `-l` 传给系统 SSH，通过 `-G` 检查目标账号和生效的身份文件列表。若别名叠加了其他 IdentityFile 或显式证书，返回 `identity_not_exclusive`。不要把管理员身份加入脚本或绕过检查。`IdentityAgent=none` 和 `BatchMode=yes` 要求目标身份能在无交互且无 agent 的条件下使用。代理跳点的身份和主机验证需单独核实。该检查无法验证私钥对应的账号权限，也无法检测同一路径下文件被换掉。

先确认旧同步器未启用，不能同时写入。以下 sync 会实际联网写入，verify 只读远端。

```sh
/usr/bin/python3 -B publish.py sync &&
/usr/bin/python3 -B publish.py verify &&
/usr/bin/python3 -B publish.py sync
/usr/bin/python3 -B publish.py status
```

预期首次空目录为 published、verified、unchanged，failures 为 0，无 pending。若已存在相同版本可返回 verified。管理员检查 `/srv/yunqidoc-radar/www/index.html` 的权限和 SHA-256 对应审核结果，Web 进程可读，旧站仍在服务。发现问题先停，不切换。

## 4. 单独授权切换与回滚

管理员把完整候选 vhost 放在不被加载的私有目录，设置 CANDIDATE 为该文件的绝对路径。事先通过隔离环境验证私有访问、同源旧缓存与回滚。以下 Bash 函数仅用于前述独占普通文件场景，要求 GNU mktemp、cp、mv，配置扫描规则必须排除隐藏暂存文件。确保没有其他配置写入者。保留同一会话中的 VHOST、BACKUP 变量。若配置包含特殊 ACL 或安全标签，先由管理员确认可被保留。

```bash
apply_yunqidoc_vhost() {
    local stage
    test -n "$VHOST" && test -n "$BACKUP" && test -n "$1" || return 1
    sudo test -f "$1" && sudo test -f "$VHOST" && sudo test ! -L "$VHOST" || return 1
    stage=$(sudo mktemp "$(dirname "$VHOST")/.yunqidoc.XXXXXXXX") || return 1
    sudo cp -p -- "$VHOST" "$stage" &&
    sudo sh -c 'cat "$1" > "$2"' sh "$1" "$stage" &&
    sudo mv -fT -- "$stage" "$VHOST" &&
    sudo nginx -t && sudo systemctl reload nginx
}
restore_yunqidoc_vhost() {
    apply_yunqidoc_vhost "$BACKUP/original.conf" &&
    sudo cmp -s "$VHOST" "$BACKUP/original.conf"
}
```

只有以下预检查通过后才切换。若旧配置已改变，重新备份和审核。语法检查或 reload 失败立即恢复，恢复失败由管理员接管，不能继续启用同步。

```bash
if sudo cmp -s "$VHOST" "$BACKUP/original.conf" && test -n "$CANDIDATE"; then
    apply_yunqidoc_vhost "$CANDIDATE" || restore_yunqidoc_vhost
fi
```

对已授权和未授权客户端分别检查 `/` 和 `/index.html`。授权端应得到 200、HTML、正确日期和 8 个页签，下载正文摘要与 Mac 一致。未授权端应得到 401、403 或受控登录，绝不能取得正文。检查 `/incoming/`、`/RADAR_TARGET`、`/refresh`、`/validation`、旧 API、静态路径、其他虚拟主机和 CDN 不暴露内容。任一验收失败立即执行 `restore_yunqidoc_vhost` 并复查旧站页面、后台、上传和数据库访问。切换失败可保留新目录供排查。

## 5. 选择是否自动同步，最后再安装

先用 status 确认已出现 dashboard_approval，且其摘要等于人工批准的完整看板。需手动模式 sync 成功并读回一致才生成此记录。preview、audit、verify、其他展示模式或失去提交确认均不能代替这一步。

逐版审批时保留 `automatic_dashboard=false` 和审核摘要。新版本被阻止是预期行为。若确认完整看板只向受信任使用者开放，并明确接受未来文本自动过滤的剩余风险，才可在副本中清空 `approved_sha256` 并改为 `automatic_dashboard=true`。自动模式每次仍重新过滤及独立扫描。非空摘要始终优先限制内容。代码或模板发生变化须重新手动批准。若目标、身份路径或目录更换，目标绑定不一致会中止，须先独立核实并设计状态迁移，不可删状态绕过。

以下仅在另行批准启用后，于同一 Mac 用户会话执行。保留模板不动，遇到已有文件或同名任务先核实，不覆盖。

```sh
cd /Users/tangchangrui/paintingPC/yunqidoc-radar-candidate
domain="gui/$(id -u)"
agent="$HOME/Library/LaunchAgents/local.yunqidoc.radar.plist"
test -d "$HOME/Library/LaunchAgents" && test ! -e "$agent" &&
cp -n local.yunqidoc.radar.plist.template "$agent" &&
/usr/bin/plutil -replace Disabled -bool false "$agent" &&
/usr/bin/plutil -lint -- "$agent" &&
/bin/launchctl bootstrap "$domain" "$agent" &&
/bin/launchctl print "$domain/local.yunqidoc.radar"
```

RunAtLoad 保持 false。检查下一个 300 秒周期的 status 和翌日最终 render 后的时间、摘要及远端 verify。VPN 不通时等待路径恢复，再检查是否重试成功。任务不会唤醒 Mac。

**停用与旧站回滚**。先将本地 `destination.json` 的 enabled 改为 false，确认无进行中的写入。若已经安装，执行以下命令，把副本移出自动加载目录。未安装则跳过。

```sh
agent="$HOME/Library/LaunchAgents/local.yunqidoc.radar.plist"
/bin/launchctl bootout "gui/$(id -u)" "$agent" &&
mv -n "$agent" "$agent.disabled.$(date +%s)"
```

确认没有该任务后由管理员执行 `restore_yunqidoc_vhost`，重新检查旧站及缓存。保留旧数据、原配置备份、候选目录和状态。`state/previous.html` 仅是上一份已确认的看板，不能替代旧站备份。若发生访问控制失效，优先在服务端立即阻断访问或回切，无需等待 Mac。
