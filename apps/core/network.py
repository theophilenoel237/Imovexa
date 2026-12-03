import ipaddress
from urllib.parse import urlsplit
from django.conf import settings
from django.utils.http import url_has_allowed_host_and_scheme


def safe_internal_redirect(request, fallback='/', referrer=None):
    """Return a validated same-site redirect target or an internal fallback."""
    destination = referrer if referrer is not None else request.META.get('HTTP_REFERER')
    if not isinstance(destination, str) or not destination.strip():
        return fallback
    destination = destination.strip()
    try:
        parsed = urlsplit(destination)
    except ValueError:
        return fallback
    if any(character in destination for character in ('\r', '\n', '\t')):
        return fallback
    if parsed.scheme or parsed.netloc:
        if not url_has_allowed_host_and_scheme(
            url=destination,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return fallback
    elif not destination.startswith('/') or destination.startswith('//'):
        return fallback
    if not url_has_allowed_host_and_scheme(
        url=destination,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return fallback
    return destination


def get_client_ip(request):
    remote_address = request.META.get('REMOTE_ADDR', '').strip()
    try:
        remote_ip = ipaddress.ip_address(remote_address)
    except ValueError:
        return None

    trusted_networks = []
    for network in settings.TRUSTED_PROXY_IPS:
        try:
            trusted_networks.append(ipaddress.ip_network(network, strict=False))
        except (TypeError, ValueError):
            continue
    trusted_networks = tuple(trusted_networks)
    if not any(remote_ip in network for network in trusted_networks):
        return str(remote_ip)

    forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if not forwarded_for:
        return str(remote_ip)

    try:
        forwarded_ips = [
            ipaddress.ip_address(address.strip())
            for address in forwarded_for.split(',')
        ]
    except ValueError:
        return str(remote_ip)

    client_ip = remote_ip
    for forwarded_ip in reversed(forwarded_ips):
        if not any(client_ip in network for network in trusted_networks):
            break
        client_ip = forwarded_ip
    return str(client_ip)
