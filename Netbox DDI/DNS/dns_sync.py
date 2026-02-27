def main():

    import os
    import json
    import ipaddress
    import subprocess
    import pynetbox
    from dotenv import load_dotenv
    import urllib3

    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    load_dotenv()

    NETBOX_URL = os.getenv("NETBOX_URL")
    NETBOX_TOKEN = os.getenv("NETBOX_TOKEN")
    DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"

    DNS_JSON = r"YOUR_PATH"

    ENFORCE_DEVICE_ONLY = False
    ENABLE_REACHABILITY_TEST = True

    SITE_NAME = "YOUR_SITE_NAME"
    DEVICE_ROLE_NAME = "YOUR_ROLE"
    DEVICE_TYPE_NAME = "YOUR_TYPE"
    DNS_TAG_NAME = "YOUR_TYPE"

    DNS_STATIC_VALUE = "choice1"

    print("=" * 60)
    print("DNS SYNC + PROMOTION")
    print(f"DRY_RUN: {DRY_RUN}")
    print("=" * 60)

    nb = pynetbox.api(NETBOX_URL, token=NETBOX_TOKEN)
    nb.http_session.verify = False

    with open(DNS_JSON, "r", encoding="utf-8") as f:
        dns_records = json.load(f)

    site = nb.dcim.sites.get(name=SITE_NAME)
    device_role = nb.dcim.device_roles.get(name=DEVICE_ROLE_NAME)
    device_type = nb.dcim.device_types.get(model=DEVICE_TYPE_NAME)

    if not site or not device_role or not device_type:
        print("ERROR: Site, Device Role, or Device Type not found.")
        return

    tag = nb.extras.tags.get(name=DNS_TAG_NAME)
    if not tag and not DRY_RUN:
        tag = nb.extras.tags.create({
            "name": DNS_TAG_NAME,
            "slug": DNS_TAG_NAME.lower().replace("_", "-")
        })

    dns_ip_map = {}

    for rec in dns_records:
        if rec.get("RecordType") != "A":
            continue
        if rec.get("Timestamp") is not None:
            continue

        ip = rec.get("IPAddress")
        fqdn = rec.get("FQDN")

        if not ip or not fqdn:
            continue

        dns_ip_map.setdefault(ip, []).append(fqdn)

    def is_private(ip):
        return ipaddress.ip_address(ip).is_private

    def ping(ip):
        try:
            result = subprocess.run(
                ["ping", "-n", "1", "-w", "1000", ip],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return result.returncode == 0
        except:
            return False

    def in_dhcp_prefix(ip):
        prefixes = nb.ipam.prefixes.filter(contains=ip)
        for p in prefixes:
            if p.custom_fields.get("dhcp_enabled"):
                return True
        return False

    # ==========================
    # MAIN LOOP
    # ==========================

    for ip, hostnames in dns_ip_map.items():

        duplicate = len(hostnames) > 1
        fqdn = hostnames[0]
        hostname = fqdn.split(".")[0]

        try:
            ip_obj_list = list(nb.ipam.ip_addresses.filter(address=ip))
        except:
            continue

        # ========================================
        # CASE 1 — IP EXISTS → UPDATE
        # ========================================

        if ip_obj_list:

            ip_obj = ip_obj_list[0]

            parent_prefix = list(nb.ipam.prefixes.filter(contains=ip))
            if parent_prefix:
                if parent_prefix[0].custom_fields.get("dhcp_enabled"):
                    continue

            if ENFORCE_DEVICE_ONLY and not ip_obj.assigned_object:
                continue

            health_status = "duplicate" if duplicate else "healthy"

            updates = {
                "custom_fields": {
                    "dns_a_record": True,
                    "dns_ptr_record": True,
                    "dns_record_type": DNS_STATIC_VALUE,
                    "dns_duplicate": duplicate,
                    "dns_health": health_status
                }
            }

            print(f"[UPDATE] {ip} → {health_status}")

            if not DRY_RUN:
                ip_obj.update(updates)

            continue

        # ========================================
        # CASE 2 — ORPHAN → PROMOTE
        # ========================================

        if not is_private(ip):
            continue

        if in_dhcp_prefix(ip):
            continue

        if ENABLE_REACHABILITY_TEST and not ping(ip):
            print(f"[SKIP - NO PING] {ip}")
            continue

        print(f"[PROMOTE] {ip} → {hostname}")

        device = nb.dcim.devices.get(name=hostname)

        if not device:
            print(f"  Creating device {hostname}")
            if not DRY_RUN:
                device = nb.dcim.devices.create({
                    "name": hostname,
                    "device_type": device_type.id,
                    "role": device_role.id,
                    "site": site.id,
                    "status": "active",
                    "tags": [{"name": DNS_TAG_NAME}]
                })

        if not device:
            continue

        # Ensure interface exists
        interface = nb.dcim.interfaces.get(device_id=device.id, name="eth0")

        if not interface:
            print("  Creating interface eth0")
            if not DRY_RUN:
                interface = nb.dcim.interfaces.create({
                    "device": device.id,
                    "name": "eth0",
                    "type": "virtual"
                })

        if not interface:
            continue

        print(f"  Creating IP {ip}/32")

        if not DRY_RUN:
            ip_obj = nb.ipam.ip_addresses.create({
                "address": f"{ip}/32",
                "status": "active",
                "assigned_object_type": "dcim.interface",
                "assigned_object_id": interface.id,
                "custom_fields": {
                    "dns_a_record": True,
                    "dns_ptr_record": True,
                    "dns_record_type": DNS_STATIC_VALUE,
                    "dns_duplicate": duplicate,
                    "dns_health": "healthy"
                },
                "tags": [{"name": DNS_TAG_NAME}]
            })

            # SET PRIMARY IP
            device.update({
                "primary_ip4": ip_obj.id
        })

    print("\nDNS Sync Complete.")


if __name__ == "__main__":
    main()