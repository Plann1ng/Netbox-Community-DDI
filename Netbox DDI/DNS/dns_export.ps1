$server = "YOUR_DHCP_SERVER"

$zones = Get-DnsServerZone -ComputerName $server |
Where-Object { $_.ZoneType -eq "Primary" -and $_.IsReverseLookupZone -eq $false }

$reverseZones = Get-DnsServerZone -ComputerName $server |
Where-Object { $_.ZoneType -eq "Primary" -and $_.IsReverseLookupZone -eq $true }

$records = @()

# Forward A records
foreach ($zone in $zones) {
    $aRecords = Get-DnsServerResourceRecord -ComputerName $server -ZoneName $zone.ZoneName |
    Where-Object { $_.RecordType -eq "A" }

    foreach ($rec in $aRecords) {
        $records += [PSCustomObject]@{
            Zone       = $zone.ZoneName
            Hostname   = $rec.HostName
            FQDN       = "$($rec.HostName).$($zone.ZoneName)"
            IPAddress  = $rec.RecordData.IPv4Address.IPAddressToString
            Timestamp  = $rec.Timestamp
            RecordType = "A"
        }
    }
}

# Reverse PTR records
foreach ($zone in $reverseZones) {
    $ptrRecords = Get-DnsServerResourceRecord -ComputerName $server -ZoneName $zone.ZoneName |
    Where-Object { $_.RecordType -eq "PTR" }

    foreach ($rec in $ptrRecords) {
        $records += [PSCustomObject]@{
            Zone       = $zone.ZoneName
            Hostname   = $rec.HostName
            FQDN       = $rec.RecordData.PtrDomainName
            IPAddress  = $null
            Timestamp  = $rec.Timestamp
            RecordType = "PTR"
        }
    }
}

$records | ConvertTo-Json -Depth 5 |
Out-File "YOUR_PATH"