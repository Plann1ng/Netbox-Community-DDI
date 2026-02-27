def main():
    import re
    import ipaddress
    import os
    import urllib3
    from netmiko import ConnectHandler
    import pynetbox
    from dotenv import load_dotenv

    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    load_dotenv()

    CORE_HOST = os.getenv("CORE_HOST")
    CORE_USERNAME = os.getenv("CORE_USERNAME")
    CORE_PASSWORD = os.getenv("CORE_PASSWORD")
    
    NETBOX_URL = os.getenv("NETBOX_URL")
    NETBOX_TOKEN = os.getenv("NETBOX_TOKEN")

    DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"

    if not NETBOX_URL.startswith("https://"):
        raise Exception("Refusing to run against non-HTTPS NetBox")

    print("=" * 60)
    print("FULL VLAN SYNC MODE")
    print(f"DRY RUN: {DRY_RUN}")
    print(f"NetBox URL: {NETBOX_URL}")
    print("=" * 60)

    # -----------------------------
    # Connect NetBox
    # -----------------------------
    nb = pynetbox.api(NETBOX_URL, token=NETBOX_TOKEN)
    nb.http_session.verify = False

    print(nb.status())

    # Ensure tag exists
    ddi_tag = nb.extras.tags.get(name="Stromsund DDI")
    if not ddi_tag:
        print("Creating tag 'Stromsund DDI'")
        if not DRY_RUN:
            ddi_tag = nb.extras.tags.create({
                "name": "Stromsund DDI",
                "slug": "stromsund-ddi"
            })

    # -----------------------------
    # VRF Normalization
    # -----------------------------
    def match_vrf(core_vrf_name):
        if not core_vrf_name:
            return None

        for vrf in nb.ipam.vrfs.all():
            if vrf.name.upper().replace("VRF_", "") == core_vrf_name.upper():
                return vrf

        return None


    # -----------------------------
    # Connect Core
    # -----------------------------
    device = {
        "device_type": "cisco_ios",
        "host": CORE_HOST,
        "username": CORE_USERNAME,
        "password": CORE_PASSWORD,
    }
    conn = ConnectHandler(**device)

    # -----------------------------
    # Get VLAN list
    # -----------------------------
    vlan_output = conn.send_command("show vlan brief")
    vlan_pattern = re.compile(r"^(\d+)\s+(\S+)\s+", re.MULTILINE)
    core_vlans = {int(v): name for v, name in vlan_pattern.findall(vlan_output)}

    print(f"VLANs detected on core: {len(core_vlans)}")

    # -----------------------------
    # Process Each VLAN
    # -----------------------------
    for vid, core_name in core_vlans.items():

        print(f"\nProcessing VLAN {vid}")

        # ---- Fetch SVI config ----
        run_output = conn.send_command(f"show run interface Vlan{vid}")

        ip_match = re.search(
            r"ip address (\d+\.\d+\.\d+\.\d+) (\d+\.\d+\.\d+\.\d+)",
            run_output
        )

        vrf_match = re.search(
            r"(?:ip vrf forwarding|vrf forwarding) (\S+)",
            run_output
        )

        vrf_name = vrf_match.group(1) if vrf_match else None

        # ---- VLAN ----
        nb_vlan = nb.ipam.vlans.get(vid=vid)

        if not nb_vlan:
            print("[CREATE] VLAN")
            if not DRY_RUN:
                nb_vlan = nb.ipam.vlans.create({
                    "vid": vid,
                    "name": core_name,
                    "status": "active",
                    "tags": [{"name": "Stromsund DDI"}]
                })
        else:
            print("")

        # If no SVI, skip L3 handling
        if not ip_match:
            print("No SVI IP configured → skipping prefix/gateway")
            continue

        ip_addr = ip_match.group(1)
        netmask = ip_match.group(2)
        network = ipaddress.IPv4Network(f"{ip_addr}/{netmask}", strict=False)

        prefix_str = str(network)
        gateway_str = f"{ip_addr}/{network.prefixlen}"

        print(f"Derived prefix: {prefix_str}")
        print(f"Gateway: {gateway_str}")
        print(f"Core VRF: {vrf_name}")

        # ---- Prefix ----
        prefixes = list(nb.ipam.prefixes.filter(prefix=prefix_str))

        if not prefixes:
            print("[CREATE] Prefix")

            prefix_payload = {
                "prefix": prefix_str,
                "status": "active",
                "vlan": nb_vlan.id,
                "tags": [{"name": "Stromsund DDI"}]
            }

            matched_vrf = match_vrf(vrf_name)
            if matched_vrf:
                prefix_payload["vrf"] = matched_vrf.id
            elif vrf_name:
                print(f"Warning: VRF '{vrf_name}' not matched in NetBox")

            if not DRY_RUN:
                nb_prefix = nb.ipam.prefixes.create(prefix_payload)
            else:
                nb_prefix = None
        else:
            nb_prefix = prefixes[0]
            print(f"Prefix exists in VRF: {nb_prefix.vrf}")

        if not nb_prefix:
            continue

        # ---- Gateway IP ----
        vrf_id = nb_prefix.vrf.id if nb_prefix.vrf else None

        host_ip = gateway_str.split("/")[0]

        existing_ips = list(
            nb.ipam.ip_addresses.filter(
            address=host_ip
        )
    )

        if not existing_ips:
            print("[CREATE] Gateway IP")

            payload = {
                "address": gateway_str,
                "status": "active",
                "description": f"Gateway VLAN {vid} ({core_name})",
                "tags": [{"name": "Stromsund DDI"}]
            }

            if vrf_id:
                payload["vrf"] = vrf_id

            if not DRY_RUN:
                nb.ipam.ip_addresses.create(payload)
        else:
            print("Gateway already exists")

    conn.disconnect()
    print("\nSync complete.")

if __name__ == "__main__":
    main()
