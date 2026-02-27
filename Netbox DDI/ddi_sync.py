# ddi_sync.py

from VLAN import vlan_sync
from DHCP import dhcp_scopes_sync
from DHCP import dhcp_utilization
from DNS import dns_sync
from DNS import dns_reverse_sync
from DNAC import dnac_sync



def main():
    print("==== DDI SYNC START ====")

    print("\n--- VLAN SYNC ---")
    vlan_sync.main()

    print("\n--- DHCP SCOPE SYNC ---")
    dhcp_scopes_sync.main()

    print("\n--- DHCP UTILIZATION ---")
    dhcp_utilization.main()

    print("\n--- DNS SYNC ---")
    dns_sync.main()
    print("\n==== DDI SYNC COMPLETE ====")

    print("\n--- DNS REVERSE SYNC ---")
    dns_reverse_sync.main()
    print("\n==== DDI SYNC COMPLETE ====")

    print("\n--- DNAC Device Sync ---")
    dnac_sync.main()
    print("\n==== DDI SYNC COMPLETE ====")


if __name__ == "__main__":
    main()