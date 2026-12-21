"""Keep credentials out of graph history and user-visible errors."""
import os


def redact(value):
    message = str(value)
    secrets = [v for k, v in os.environ.items() if len(v) > 5 and
               any(part in k.upper() for part in ('KEY', 'TOKEN', 'PASSWORD', 'DATABASE_URL'))]
    for secret in sorted(secrets, key=len, reverse=True):
        message = message.replace(secret, '[REDACTED]')
    return message
