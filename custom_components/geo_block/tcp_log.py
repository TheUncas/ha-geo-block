"""Configure the built-in NGINX listeners and optional TCP accept logging."""


def tcp_listeners(log_connections: bool, lan_enabled: bool) -> tuple[str, str, str]:
    """Return the main configuration and the two HTTP servers' listen directives."""
    if not log_connections:
        return (
            "",
            "listen 443 ssl;\n        listen [::]:443 ssl;",
            "listen 8123 ssl;\n        listen [::]:8123 ssl;" if lan_enabled else "",
        )

    # Stream logs the peer at accept. 'pass' hands the same connection to HTTP.
    lan_stream = """
    server {
        listen 8123;
        listen [::]:8123;
        pass unix:/run/geo-block-lan.sock;
    }""" if lan_enabled else ""
    stream = f"""load_module /usr/lib/nginx/modules/ngx_stream_module.so;
stream {{
    error_log stderr info;
    server {{
        listen 443;
        listen [::]:443;
        pass unix:/run/geo-block-public.sock;
    }}{lan_stream}
}}
"""
    return (
        stream,
        "listen unix:/run/geo-block-public.sock ssl;",
        "listen unix:/run/geo-block-lan.sock ssl;" if lan_enabled else "",
    )
