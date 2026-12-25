"""Keep credentials out of graph history and user-visible errors."""
import os


def redact(value):
    message = str(value)
    secrets = [v for k, v in os.environ.items() if len(v) > 5 and
               any(part in k.upper() for part in ('KEY', 'TOKEN', 'PASSWORD', 'DATABASE_URL'))]
    for secret in sorted(secrets, key=len, reverse=True):
        message = message.replace(secret, '[REDACTED]')
    return message


def connection_hint(error):
    """Classify the underlying transport error rather than blaming model generation."""
    current=error
    seen=set()
    names=[]
    while current is not None and id(current) not in seen:
        seen.add(id(current));names.append(type(current).__name__.lower())
        current=current.__cause__ or current.__context__
    if any(name in ('connecttimeout','connecterror') for name in names):
        return 'Chưa kết nối được tới API: kiểm tra cổng HTTPS, Tailscale Serve/proxy và firewall trên host. Tăng thời gian thinking không xử lý lỗi kết nối này.'
    if any(name=='readtimeout' for name in names):
        return 'Đã tới bước chờ dữ liệu API: kiểm tra queue/provider, log inference và stream. Timeout này chưa đủ để kết luận model bị treo.'
    return ''
