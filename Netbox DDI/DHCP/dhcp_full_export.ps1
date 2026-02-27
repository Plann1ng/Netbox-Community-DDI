$server = "dc01.stromsund.se"

$allScopes = @()

foreach ($scope in Get-DhcpServerv4Scope -ComputerName $server) {

    $scopeId = $scope.ScopeId

    # -------------------------
    # Get Reservations
    # -------------------------
    $reservations = Get-DhcpServerv4Reservation `
        -ComputerName $server `
        -ScopeId $scopeId `
        -ErrorAction SilentlyContinue

    # -------------------------
    # Get Exclusions
    # -------------------------
    $exclusions = Get-DhcpServerv4ExclusionRange `
        -ComputerName $server `
        -ScopeId $scopeId `
        -ErrorAction SilentlyContinue

    # -------------------------
    # Get Lease Counts ONLY
    # -------------------------
    $leaseStats = Get-DhcpServerv4Lease `
        -ComputerName $server `
        -ScopeId $scopeId `
        -ErrorAction SilentlyContinue |
        Group-Object AddressState

    $activeLeaseCount = 0
    $inactiveLeaseCount = 0

    foreach ($group in $leaseStats) {
        if ($group.Name -eq "Active") {
            $activeLeaseCount = $group.Count
        }
        else {
            $inactiveLeaseCount += $group.Count
        }
    }

    # -------------------------
    # DHCP Options
    # -------------------------
    $dnsOption = Get-DhcpServerv4OptionValue `
        -ComputerName $server `
        -ScopeId $scopeId `
        -OptionId 6 `
        -ErrorAction SilentlyContinue

    $routerOption = Get-DhcpServerv4OptionValue `
        -ComputerName $server `
        -ScopeId $scopeId `
        -OptionId 3 `
        -ErrorAction SilentlyContinue

    $domainOption = Get-DhcpServerv4OptionValue `
        -ComputerName $server `
        -ScopeId $scopeId `
        -OptionId 15 `
        -ErrorAction SilentlyContinue

    # -------------------------
    # Build Scope Object
    # -------------------------
    $scopeObject = [PSCustomObject]@{
        ScopeId            = $scope.ScopeId
        SubnetMask         = $scope.SubnetMask
        Name               = $scope.Name
        Description        = $scope.Description
        State              = $scope.State
        StartRange         = $scope.StartRange
        EndRange           = $scope.EndRange
        LeaseDurationDays  = $scope.LeaseDuration.Days
        DNSServers         = $dnsOption.Value
        Gateway            = $routerOption.Value
        DNSDomain          = $domainOption.Value
        Reservations       = $reservations
        ReservationCount   = $reservations.Count
        Exclusions         = $exclusions
        ActiveLeaseCount   = $activeLeaseCount
        InactiveLeaseCount = $inactiveLeaseCount
    }

    $allScopes += $scopeObject
}

# -------------------------
# Failover
# -------------------------
$failover = Get-DhcpServerv4Failover -ComputerName $server |
Select Name, PartnerServer, Mode, State

# -------------------------
# Final Output
# -------------------------
$output = @{
    Server    = $server
    Timestamp = (Get-Date)
    Failover  = $failover
    Scopes    = $allScopes
}

$output | ConvertTo-Json -Depth 10 |
Out-File "YOUR_PATH"