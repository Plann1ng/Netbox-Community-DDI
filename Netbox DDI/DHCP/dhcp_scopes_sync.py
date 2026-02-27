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
    DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"

    JSON_FILE = r"Your_Path"

    print("==== DHCP SCOPE SYNC START ====")
    print(f"DRY_RUN: {DRY_RUN}")

    nb = pynetbox.api(NETBOX_URL, token=NETBOX_TOKEN)
    nb.http_session.verify = False


    # =========================
    # HELPERS
    # =========================

    def derive_prefix(scope_id, subnet_mask):
        network = ipaddress.IPv4Network(f"{scope_id}/{subnet_mask}", strict=False)
        return str(network)


    def find_prefix(prefix_str):
        """
        VRF-aware lookup.
        Do NOT hardcode VRF.
        """    
        matches = list(nb.ipam.prefixes.filter(prefix=prefix_str))

        if not matches:
            return None

        if len(matches) == 1:
            return matches[0]

        # Multiple matches (VRF cases)
        print(f"⚠ Multiple prefixes found for {prefix_str}, selecting first match")
        return matches[0]


    def update_prefix_metadata(nb_prefix, scope, failover_partner):

        updates = {
            "custom_fields": {
                "dhcp_enabled": True,
                "dhcp_scope_start": scope.get("StartRange") or "",
                "dhcp_scope_end": scope.get("EndRange") or "",
                "dhcp_scope_state": scope.get("State") or "",
                "dhcp_failover_partner": failover_partner or "",
            }
        }

        print("DEBUG UPDATES:", updates)

        if not DRY_RUN:
            try:
                nb_prefix.update(updates)
            except Exception as e:
                print("❌ UPDATE FAILED:", nb_prefix.prefix)
                print("ERROR:", e)
                print("Payload was:", updates)


    # =========================
    # LOAD JSON
    # =========================

    with open(JSON_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    scopes = data.get("Scopes", [])
    failover_data = data.get("Failover")

    failover_partner = None
    if isinstance(failover_data, dict):
        failover_partner = failover_data.get("PartnerServer")

    print(f"Total scopes in DHCP export: {len(scopes)}")

    seen_prefixes = set()
    missing_prefixes = []

    # =========================
    # MAIN LOOP
    # =========================

    for scope in scopes:

        scope_id = scope.get("ScopeId")
        subnet_mask = scope.get("SubnetMask")
 
        if not scope_id or not subnet_mask:
            print(f"⚠ Skipping invalid scope entry: {scope}")
            continue

        # Optional safety
        if scope.get("State") != "Active":
            print(f"Skipping inactive scope: {scope_id}")
            continue

        prefix_str = derive_prefix(scope_id, subnet_mask)

        print(f"\nProcessing scope {scope_id} -> {prefix_str}")

        nb_prefix = find_prefix(prefix_str)

        # -------------------------
        # CREATE IF MISSING
        # -------------------------
        if not nb_prefix:
            print(f"[CREATE] Prefix from DHCP: {prefix_str}")

            payload = {
                "prefix": prefix_str,
                "status": "active",
                "custom_fields": {
                    "dhcp_enabled": True,
                    "dhcp_scope_start": scope.get("StartRange"),
                    "dhcp_scope_end": scope.get("EndRange"),
                    "dhcp_scope_state": scope.get("State"),
                    "dhcp_failover_partner": failover_partner,
                }
            }

            if not DRY_RUN:
                nb_prefix = nb.ipam.prefixes.create(payload)
            else:
                nb_prefix = None

        if nb_prefix:

            seen_prefixes.add(prefix_str)

            update_prefix_metadata(nb_prefix, scope, failover_partner)

            print(f"✓ Updated prefix metadata: {prefix_str}")

    # =========================
    # DRIFT CHECK (PREFIX WITHOUT DHCP)
    # =========================

    print("\nChecking for prefixes marked dhcp_enabled but missing scope...")

    all_prefixes = nb.ipam.prefixes.filter(cf_dhcp_enabled=True)

    for nb_prefix in all_prefixes:
        if nb_prefix.prefix not in seen_prefixes:
            print(f"⚠ Prefix marked DHCP-enabled but no scope found: {nb_prefix.prefix}")

    # =========================
    # SUMMARY
    # =========================

    print("\n==== SUMMARY ====")
    print(f"Processed scopes: {len(scopes)}")
    print(f"Missing prefixes in NetBox: {len(missing_prefixes)}")

    if missing_prefixes:
        print("\nMissing prefix list:")
        for p in missing_prefixes:
            print(f"  - {p}")

    print("\n==== DHCP SCOPE SYNC COMPLETE ====")

if __name__ == "__main__":
    main()