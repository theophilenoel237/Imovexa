import ipaddress
from django.conf import settings


def get_client_ip(request):
    remote_address = request.META.get('REMOTE_ADDR', '').strip()
    try:
        remote_ip = ipaddress.ip_address(remote_address)
    except ValueError:
        return None

    trusted_networks = tuple(
        ipaddress.ip_network(network, strict=False)
        for network in settings.TRUSTED_PROXY_IPS
    )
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
