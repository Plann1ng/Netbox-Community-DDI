def main():

    import os
    import socket
    import pynetbox
    from dotenv import load_dotenv
    import urllib3

    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    load_dotenv()

    NETBOX_URL = os.getenv("NETBOX_URL")
    NETBOX_TOKEN = os.getenv("NETBOX_TOKEN")
    DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"

    print("=" * 60)
    print("IPAM DNS NAME SYNC")
    print(f"DRY_RUN: {DRY_RUN}")
    print("=" * 60)

    nb = pynetbox.api(NETBOX_URL, token=NETBOX_TOKEN)
    nb.http_session.verify = False

    def reverse_lookup(ip):
        try:
            name, _, _ = socket.gethostbyaddr(ip)
            return name.lower().rstrip(".")
        except:
            return None

    # Only active IPs
    ip_list = nb.ipam.ip_addresses.filter(status="active")

    for ip_obj in ip_list:

        if not ip_obj.address.endswith("/32"):
            continue

        if ip_obj.dns_name:
            continue

        ip = ip_obj.address.split("/")[0]

        ptr = reverse_lookup(ip)

        if not ptr:
            continue

        print(f"[UPDATE] {ip} → {ptr}")

        if not DRY_RUN:
            ip_obj.update({"dns_name": ptr})

    print("\nDNS Name Sync Complete.")


if __name__ == "__main__":
    main()