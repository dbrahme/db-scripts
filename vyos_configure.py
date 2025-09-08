import ipaddress
from termcolor import colored
import paramiko
import logging


def prompt_and_validate_ip(message):
    while True:
        ip = input(message)
        try:
            ipaddress.IPv4Address(ip)
            return ip
        except ipaddress.AddressValueError:
            print(colored('Please enter a valid IP address', 'red'))


def ssh_client():
    key_path = '/import/tools/support/saas-support/SAAS-SUPPORT-KEY-PAIR.pem'
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    username = 'vyos'  # input('Enter vyos instance username: ')
    ip = input('Enter the public ip address of the vyos instance: ')
    try:
        client.connect(hostname=ip, username=username,
                       pkey=paramiko.RSAKey.from_private_key_file(key_path))
        return client
    except Exception as e:
        logging.error(e)


def configure_vyos():
    vti_ip = prompt_and_validate_ip("Enter Virtual Tunnel IP address: ")
    local_id = input("Enter Local Identity: ")
    remote_id = input("Enter Remote Identity: ")
    psk_secret = input("Enter PSK Secret: ")
    service_ip = prompt_and_validate_ip("Enter Service IP (used for protocol services): ")
    cloud_ip = prompt_and_validate_ip("Enter Cloud Service IP address: ")
    primary_ip = prompt_and_validate_ip("Enter Primary Source IP: ")
    secondary_ip = prompt_and_validate_ip("Enter Secondary Source IP: ")
    routing_type = input("Do you want to configure Static or Dynamic (BGP) routing? [static/dynamic]: ")
    while routing_type not in ['static', 'dynamic']:
        print(colored('Invalid routing type. Chose from [static/dynamic]', 'red'))
        routing_type = input("Do you want to configure Static or Dynamic (BGP) routing? [static/dynamic]: ")
    if routing_type == 'dynamic':
        vyos_as = input("Enter VyOS AS number: ")
        infoblox_as = input("Enter Infoblox AS number: ")
    command_list_1 = [
        '#!/bin/vbash',
        'source /opt/vyatta/etc/functions/script-template',
        'configure',
        f'set interfaces vti vti0 address {vti_ip}/32',
        f"set vpn ipsec authentication psk niosxaas-identity id '{local_id}'",
        f"set vpn ipsec authentication psk niosxaas-identity secret '{psk_secret}'",
        'set vpn ipsec ike-group niosxaas-ike proposal 1 dh-group 14',
        'set vpn ipsec ike-group niosxaas-ike proposal 1 encryption aes256gcm128',
        'set vpn ipsec ike-group niosxaas-ike proposal 1 hash sha256',
        'set vpn ipsec ike-group niosxaas-ike proposal 1 prf prfsha256',
        'set vpn ipsec ike-group niosxaas-ike key-exchange ikev2',
        'set vpn ipsec esp-group niosxaas-esp proposal 1 encryption aes256gcm128',
        'set vpn ipsec esp-group niosxaas-esp proposal 1 hash sha256',
        'set vpn ipsec interface vti0',
        'set vpn ipsec interface eth0',
        'set vpn ipsec log level 2',
        'set vpn ipsec options disable-route-autoinstall',
        f"set vpn ipsec site-to-site peer niosxaas-s2s authentication local-id '{local_id}'",
        'set vpn ipsec site-to-site peer niosxaas-s2s authentication mode pre-shared-secret',
        f"set vpn ipsec site-to-site peer niosxaas-s2s authentication remote-id '{remote_id}'",
        'set vpn ipsec site-to-site peer niosxaas-s2s connection-type initiate',
        'set vpn ipsec site-to-site peer niosxaas-s2s default-esp-group niosxaas-esp',
        'set vpn ipsec site-to-site peer niosxaas-s2s ike-group niosxaas-ike',
        'set vpn ipsec site-to-site peer niosxaas-s2s ikev2-reauth inherit',
        'set vpn ipsec site-to-site peer niosxaas-s2s local-address any',
        f'set vpn ipsec site-to-site peer niosxaas-s2s remote-address {cloud_ip}',
        'set vpn ipsec site-to-site peer niosxaas-s2s tunnel 1 local prefix 0.0.0.0/0',
        'set vpn ipsec site-to-site peer niosxaas-s2s tunnel 1 remote prefix 0.0.0.0/0',
        'set vpn ipsec site-to-site peer niosxaas-s2s vti bind vti0',
        'set vpn ipsec site-to-site peer niosxaas-s2s vti esp-group niosxaas-esp'
    ]

    if routing_type == 'static':
        command_list_2 = [
            f'set protocols static route {service_ip}/32 interface vti0',
            f'set protocols static route {primary_ip}/32 interface vti0'
        ]
    elif routing_type == 'dynamic':
        command_list_2 = [
            f'set protocols bgp system-as {vyos_as}',
            'set protocols bgp timers holdtime 90',
            'set protocols bgp timers keepalive 30',
            'set protocols bgp address-family ipv4-unicast network 192.168.0.0/16',
            'set protocols bgp address-family ipv4-unicast network 172.17.0.0/16',
            'set protocols bgp address-family ipv4-unicast network 10.0.0.0/8',
            f'set protocols bgp neighbor {primary_ip} address-family ipv4-unicast',
            f'set protocols bgp neighbor {primary_ip} remote-as {infoblox_as}',
            f'set protocols bgp neighbor {primary_ip} update-source {vti_ip}'
            f'set protocols bgp neighbor {secondary_ip} address-family ipv4-unicast'
            f'set protocols bgp neighbor {secondary_ip} remote-as "$INFOBLOX_AS"'
            f'set protocols bgp neighbor {secondary_ip} update-source {vti_ip}'
            f'set protocols bgp neighbor {primary_ip} ebgp-multihop 2'
            f'set protocols bgp parameters router-id {vti_ip}'
            f'set protocols static route {primary_ip}/32 interface vti0'
        ]
    command_list_3 = [
        'commit',
        'save',
        'exit',
        '\n'
    ]
    command_list = command_list_1 + command_list_2 + command_list_3
    commands = '\n'.join(command_list)
    client = ssh_client()
    sftp = client.open_sftp()

    with sftp.file('/home/vyos/script.sh', 'w') as remote_file:
        remote_file.write(commands)

    sftp.close()
    client.exec_command('/bin/vbash script.sh')
    client.close()
    print('Vyos configured successfully')
