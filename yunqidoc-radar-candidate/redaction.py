"""First layer. Mask the whole free-text field, never log matched text."""
from html import unescape
import re
import unicodedata
from urllib.parse import unquote


def canonical(value):
    for _ in range(3):
        old = value
        value = unicodedata.normalize('NFKC', unescape(unquote(value)))
        if value == old:
            break
    return value


RULES = {
    'credential': r'password|passwd|authorization|bearer|secret|token|api[ _-]?key|private[ _-]?key'
                  r'|access[ _-]?key|cookie|credential|密钥|私钥|密码|口令|验证码|令牌|授权码|passphrase'
                  r'|(?:^|[^\w])(?:pwd|pass|psk|authz?|sign(?:ature)?|session(?:[._-]?id)?|x-auth|csrf|key|'
                  r'user(?:name)?|client[ _-]?id|otp|pin|sid|login|access|basic|账号|账户|签名)\s*["\x27]?\s*[:=]'
                  r'|(?:sk[-_]|gh[pousr]_|github_pat_|glpat-|akia|asia|aiza|xox[baprs]-|npm_|hf_|ya29\.)[a-z0-9_-]{8,}'
                  r'|\beyJ[\w-]+\.[\w-]+\.|-----BEGIN|ssh-(?:rsa|ed25519)|\.(?:pem|ppk|p12|pfx|kdbx)\b'
                  r'|[a-z0-9_+/=-]{28,}|(?=[a-z0-9_+-]{20,})(?=[a-z0-9_+-]{0,27}\d)[a-z0-9_+-]{20,}'
                  r'|[:=]\s*["\x27]?(?=[a-z0-9_+-]{12,})[a-z0-9_+-]{0,27}\d[a-z0-9_+-]*',
    'contact': r'@|mailto:|(?:\[\s*at\s*\]|\(\s*at\s*\)|\{\s*at\s*\})'
               r'|\bat\s+[\w-]{1,64}\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\bdot\b|\.[a-z]{2,12}\b)'
               r'|(?:\d[\s()+.-]{0,3}){10,}|[0-9]{7,}|联系方式|微信|手机号码?|手机号|电话|邮箱'
               r'|\b(?:qq|wechat|telegram|whatsapp|skype|discord|phone|tel|contact|instagram|weixin)'
               r'\s*(?:id|number|me|user|is)?\s*[:=#]\s*\S|(?:t\.me|wa\.me|discord\.gg|linkedin\.com/in|github\.com|x\.com)/'
               r'|(?:^|[^\w])(?:user|u)/[\w.-]+',
    'address': r'(?<!\d)(?:\d{1,3}\s*(?:\.|\[\.\]|\(dot\)|\[dot\])\s*){3}\d{1,3}(?!\d)'
               r'|(?:[0-9a-f]{0,4}:){3,}[0-9a-f]{0,4}|::[0-9a-f]|[0-9a-f]::'
               r'|\b(?:localhost|localdomain)\b|[\w-]+\.local\b',
    'path': r'\\|(?:^|[^\w])(?:[a-z]:/|~[\w.-]*/|\$HOME/|%userprofile%/|\.{1,2}/)'
            r'|/(?:home|users|root|tmp|etc|var|private|volumes?|opt|usr|apps?|srv|mnt|system|library|'
            r'applications|data|storage|workspace|content|run|dev|media|proc|windows|desktop|documents|'
            r'downloads|models|bin|temp|appdata|projects?|program files|\.ssh|\.aws|\.config|\.codex)(?:/|\b)'
            r'|(?<![\w:])/(?!/)[\w.~-]+/[\w.~-]+|(?:^|[\s\x60"\x27])[\w.-]+/[\w.-]+/[\w.-]+'
            r'|(?:^|[ /])\.(?:ssh|aws|netrc|npmrc|codex|env|gnupg)\b|id_rsa|id_ed25519|authorized_keys|known_hosts',
    'link_or_control': r'://|www\.|[\x00-\x08\x0b-\x1f\x7f\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]',
}
FILTERS = tuple(re.compile(pattern,re.I) for pattern in RULES.values())


def sensitive(value):
    s = canonical(value)
    return any(pattern.search(s) for pattern in FILTERS)
