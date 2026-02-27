import os
import requests
import pynetbox
from dotenv import load_dotenv
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
load_dotenv()

# =====================================================
# ENV
# =====================================================

NETBOX_URL = os.getenv("NETBOX_URL")
NETBOX_TOKEN = os.getenv("NETBOX_TOKEN")

DNAC_URL = os.getenv("DNAC_URL")
DNAC_USERNAME = os.getenv("DNAC_USERNAME")
DNAC_PASSWORD = os.getenv("DNAC_PASSWORD")

DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"

DEFAULT_SITE = ""
DEFAULT_MANUFACTURER = "Cisco"

# =====================================================
# Interface Type Mapping
# =====================================================

def map_interface_type(name):

    if name.startswith("GigabitEthernet"):
        return "1000base-t"
    if name.startswith("TenGigabitEthernet"):
        return "10gbase-x-sfpp"
    if name.startswith("TwentyFiveGigE"):
        return "25gbase-x-sfp28"
    if name.startswith("FortyGigabitEthernet"):
        return "40gbase-x-qsfpp"
    if name.startswith("HundredGigE"):
        return "100gbase-x-qsfp28"
    if name.startswith("Vlan"):
        return "virtual"
    if name.startswith("StackPort"):
        return "other"

    return "other"

# =====================================================
# Role Resolver (Switch / WLC only)
# =====================================================

def resolve_role(nb, family):

    family = family.lower()

    if "switch" in family:
        return nb.dcim.device_roles.get(name="Switch")

    if "controller" in family:
        return nb.dcim.device_roles.get(name="WLC")

    return None

# =====================================================
# Device Type Auto Creation
# =====================================================

def get_or_create_device_type(nb, model, dnac_device_id, headers):

    manufacturer = nb.dcim.manufacturers.get(name=DEFAULT_MANUFACTURER)

    if not manufacturer:
        print("[CREATE MANUFACTURER] Cisco")
        if DRY_RUN:
            return None

        manufacturer = nb.dcim.manufacturers.create({
            "name": DEFAULT_MANUFACTURER,
            "slug": DEFAULT_MANUFACTURER.lower()
        })

    device_type = nb.dcim.device_types.get(model=model)
    if device_type:
        return device_type

    print(f"[AUTO-CREATE DEVICE TYPE] {model}")

    if DRY_RUN:
        return None

    slug = model.lower().replace(" ", "-").replace(",", "")

    device_type = nb.dcim.device_types.create({
        "manufacturer": manufacturer.id,
        "model": model,
        "slug": slug,
        "part_number": model,
    })

    # Build Interface Templates from DNAC
    int_url = f"{DNAC_URL}/dna/intent/api/v1/interface/network-device/{dnac_device_id}"
    int_response = requests.get(int_url, headers=headers, verify=False)

    if int_response.status_code == 200:

        interfaces = int_response.json().get("response", [])
        created = set()

        for intf in interfaces:
            name = intf.get("portName")
            if not name:
                continue

            if name.startswith(("Loopback", "Null", "Port-channel", "Vlan")):
                continue

            if name in created:
                continue

            created.add(name)

            try:
                nb.dcim.interface_templates.create({
                    "device_type": device_type.id,
                    "name": name,
                    "type": map_interface_type(name),
                })
            except:
                pass

    # Console Template
    try:
        nb.dcim.console_port_templates.create({
            "device_type": device_type.id,
            "name": "Console",
            "type": "rj-45",
        })
    except:
        pass

    # Power Templates
    try:
        nb.dcim.power_port_templates.create({
            "device_type": device_type.id,
            "name": "PSU1",
            "type": "iec-60320-c14",
        })
        nb.dcim.power_port_templates.create({
            "device_type": device_type.id,
            "name": "PSU2",
            "type": "iec-60320-c14",
        })
    except:
        pass

    print(f"[DEVICE TYPE BUILT] {model}")

    return device_type

# =====================================================
# Runtime Interface Creation
# =====================================================

def create_runtime_interfaces(nb, device, dnac_device_id, headers):

    int_url = f"{DNAC_URL}/dna/intent/api/v1/interface/network-device/{dnac_device_id}"
    int_response = requests.get(int_url, headers=headers, verify=False)

    if int_response.status_code != 200:
        print(f"⚠ Failed fetching interfaces for {device.name}")
        return

    interfaces = int_response.json().get("response", [])

    for intf in interfaces:

        name = intf.get("portName")
        description = intf.get("description") or ""
        admin_up = intf.get("adminStatus", "").lower() == "up"

        if not name:
            continue

        if name.startswith(("Loopback", "Null", "Port-channel")):
            continue

        print(f"[CREATE INT] {device.name} {name}")

        if not DRY_RUN:
            try:
                nb.dcim.interfaces.create({
                    "device": device.id,
                    "name": name,
                    "type": map_interface_type(name),
                    "enabled": admin_up,
                    "description": description,
                })
            except:
                pass

# =====================================================
# MAIN
# =====================================================

def main():

    print("=" * 60)
    print("DNAC AUTO ONBOARD SYNC")
    print(f"DRY_RUN: {DRY_RUN}")
    print("=" * 60)

    nb = pynetbox.api(NETBOX_URL, token=NETBOX_TOKEN)
    nb.http_session.verify = False

    site = nb.dcim.sites.get(name=DEFAULT_SITE)
    if not site:
        print("ERROR: Default site not found.")
        return

    # DNAC Auth
    auth_url = f"{DNAC_URL}/dna/system/api/v1/auth/token"

    auth_response = requests.post(
        auth_url,
        auth=(DNAC_USERNAME, DNAC_PASSWORD),
        verify=False,
    )

    token = auth_response.json()["Token"]

    headers = {
        "X-Auth-Token": token,
        "Content-Type": "application/json"
    }

    # Get Devices
    devices_url = f"{DNAC_URL}/dna/intent/api/v1/network-device"
    response = requests.get(devices_url, headers=headers, verify=False)
    dnac_devices = response.json().get("response", [])

    print(f"Devices discovered in DNAC: {len(dnac_devices)}\n")

    for d in dnac_devices:

        raw_serial = d.get("serialNumber") or ""
        serial = raw_serial.split(",")[0].strip()
        raw_hostname = d.get("hostname") or ""
        hostname = raw_hostname.split(".")[0]
        mgmt_ip = d.get("managementIpAddress")
        model_raw = d.get("platformId", "")
        model = model_raw.split(",")[0].strip()
        dnac_id = d.get("id")
        family = (d.get("family") or "").lower()

        print(raw_hostname, "→", d.get("family"), "|", d.get("type"), "|", d.get("role"))

        # -------------------------------------------------
        # INFRASTRUCTURE ONLY FILTER
        # -------------------------------------------------

        allowed_families = ["switch", "controller"]

        if not any(x in family for x in allowed_families):
            print(f"[SKIP NON-INFRA] {raw_hostname} ({family})")
            continue

        if not serial or not mgmt_ip:
            continue

        role = resolve_role(nb, family)

        if not role:
            print(f"[SKIP NO ROLE] {raw_hostname}")
            continue

        existing = nb.dcim.devices.get(serial=serial)

        if existing:
            print(f"[SKIP SERIAL EXISTS] {raw_hostname}")
            continue

        # Check by device name (NetBox requires name unique per site)
        existing_by_name = nb.dcim.devices.get(name=hostname, site_id=site.id)

        if existing_by_name:
            print(f"[SKIP NAME EXISTS] {raw_hostname}")
            continue

        device_type = get_or_create_device_type(
            nb,
            model,
            dnac_id,
            headers
        )

        if not device_type:
            continue

        print(f"[CREATE DEVICE] {raw_hostname} ({serial})")

        if DRY_RUN:
            continue

        device = nb.dcim.devices.create({
            "name": hostname,
            "serial": serial,
            "device_type": device_type.id,
            "role": role.id,
            "site": site.id,
            "status": "active",
        })

        # Management Interface
        mgmt_int = nb.dcim.interfaces.create({
            "device": device.id,
            "name": "mgmt",
            "type": "virtual"
        })

        # -------------------------------------------------

        # Management IP (STRICT SAFE MODE)

        # -------------------------------------------------

        existing_ip = nb.ipam.ip_addresses.get(address=f"{mgmt_ip}/32")

        if existing_ip:

            print(f"[REUSE IP] {mgmt_ip}")

            # If IP already assigned to another device → skip
            if existing_ip.assigned_object:

                assigned_device_id = existing_ip.assigned_object.device.id

                if assigned_device_id != device.id:
                    print(f"[ROLLBACK - IP IN USE] {raw_hostname} ({mgmt_ip})")

                    if not DRY_RUN:
                        print("Device added without IP address")

                    continue

                ip_obj = existing_ip

            else:
                # IP exists but not assigned
                if not DRY_RUN:
                    existing_ip.update({
                        "assigned_object_type": "dcim.interface",
                        "assigned_object_id": mgmt_int.id,
                    })

                ip_obj = existing_ip

        else:

            print(f"[CREATE IP] {mgmt_ip}")

            if DRY_RUN:
                ip_obj = None
            else:
                ip_obj = nb.ipam.ip_addresses.create({
                    "address": f"{mgmt_ip}/32",
                    "status": "active",
                    "assigned_object_type": "dcim.interface",
                    "assigned_object_id": mgmt_int.id,
                })


        # Set Primary IP
        if ip_obj and not DRY_RUN:
            device.update({
                "primary_ip4": ip_obj.id
            })

        create_runtime_interfaces(nb, device, dnac_id, headers)

    print("\nAUTO ONBOARD Sync Complete.")


if __name__ == "__main__":
    main()