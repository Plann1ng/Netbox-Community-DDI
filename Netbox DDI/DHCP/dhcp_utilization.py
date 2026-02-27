def main():
    import os
    import json
    import ipaddress
    import pynetbox
    from dotenv import load_dotenv
    import urllib3

    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # =========================
    # CONFIG
    # =========================

    load_dotenv()

    NETBOX_URL = os.getenv("NETBOX_URL")
    NETBOX_TOKEN = os.getenv("NETBOX_TOKEN")

    DRY_RUN = False
    TARGET_PREFIX = None  # Test only this subnet

    JSON_FILE = r"YOUR_PATH"

    print("==== DHCP UTILIZATION START ====")
    print(f"DRY_RUN: {DRY_RUN}")
    print(f"TARGET_PREFIX: {TARGET_PREFIX}")

    nb = pynetbox.api(NETBOX_URL, token=NETBOX_TOKEN)
    nb.http_session.verify = False


    # =========================
    # HELPERS
    # =========================

    def derive_prefix(scope_id, subnet_mask):
        network = ipaddress.IPv4Network(f"{scope_id}/{subnet_mask}", strict=False)
        return str(network)

    def build_util_bar(percent, width=20):

        filled = int((percent / 100) * width)
        empty = width - filled

        bar = "█" * filled + "░" * empty

        return f"{bar} {percent}%"


    def count_range_size(start_ip, end_ip):
        start = int(ipaddress.IPv4Address(start_ip))
        end = int(ipaddress.IPv4Address(end_ip))
        return (end - start) + 1





    # =========================
    # LOAD JSON
    # =========================

    with open(JSON_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    scopes = data.get("Scopes", [])

    # =========================
    # MAIN LOOP
    # =========================

    for scope in scopes:

        if scope.get("State") != "Active":
            continue

        prefix_str = derive_prefix(scope["ScopeId"], scope["SubnetMask"])

        if TARGET_PREFIX and prefix_str != TARGET_PREFIX:
            continue

        print(f"\nProcessing {prefix_str}")

        start_range = scope.get("StartRange")
        end_range = scope.get("EndRange")
        exclusions = scope.get("Exclusions", [])
        active_leases = scope.get("ActiveLeaseCount", 0)

        if not start_range or not end_range:
            print("⚠ Missing range data")
            continue

        total_pool = count_range_size(start_range, end_range)

        excluded_ips = scope.get("ExcludedAddressCount", 0)

        usable_pool = total_pool - excluded_ips

        if usable_pool <= 0:
            print("⚠ Invalid usable pool size")
            continue

        utilization_percent = int(round((active_leases / usable_pool) * 100))

        print(f"Total pool size: {total_pool}")
        print(f"Excluded IPs: {excluded_ips}")
        print(f"Usable pool: {usable_pool}")
        print(f"Active leases: {active_leases}")
        print(f"Utilization: {utilization_percent}%")

        nb_prefix = nb.ipam.prefixes.get(prefix=prefix_str)

        if not nb_prefix:
            print("⚠ Prefix not found in NetBox")
            continue

        if DRY_RUN:
            print("⚠ DRY RUN - Not updating NetBox")
            continue

        util_bar = build_util_bar(utilization_percent)

        nb_prefix.update({
            "custom_fields": {
                "dhcp_utilization_percent": utilization_percent,
                "dhcp_utilization_bar": util_bar
            }
        })

        print("✔ NetBox updated")

    print("\n==== COMPLETE ====")

if __name__ == "__main__":
    main()