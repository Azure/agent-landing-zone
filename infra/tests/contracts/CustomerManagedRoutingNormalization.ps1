# Invert only the two routing gate changes and the added predicate. Keep
# historical graph fixtures and the original firewall validation intact.
function Get-CustomerManagedRoutingProjection {
    $beforeSku = (Get-FirewallBasicProjection).changes.variables.changes._validatedAzureFirewallSku.after
    $beforeMissingEgress = "and(and(and(variables('_networkIsolation'), not(parameters('deployAzureFirewall'))), not(variables('_hasExternalEgress'))), not(variables('_hasExistingRouteTable')))"
    $beforeRouteTable = "and(variables('_networkIsolation'), not(variables('_hasExistingRouteTable')))"
    $notCustomerManaged = "not(variables('_customerManagedRouting'))"
    return @{
        kind = 'object'
        changes = @{
            variables = @{
                kind = 'object'
                changes = @{
                    _customerManagedRouting = @{
                        kind = 'added'
                        after = "[and(and(and(and(and(variables('_networkIsolation'), parameters('useExistingVNet')), not(parameters('deploySubnets'))), not(parameters('deployAzureFirewall'))), not(variables('_hasExternalEgress'))), not(variables('_hasExistingRouteTable')))]"
                    }
                    _validatedAzureFirewallSku = @{
                        kind = 'changed'
                        before = $beforeSku
                        after = $beforeSku.Replace($beforeMissingEgress, "and($beforeMissingEgress, $notCustomerManaged)")
                    }
                    _createRouteTable = @{
                        kind = 'changed'
                        before = "[$beforeRouteTable]"
                        after = "[and($beforeRouteTable, $notCustomerManaged)]"
                    }
                }
            }
        }
    }
}

function ConvertTo-PreCustomerManagedRoutingGraph($Template) {
    $copy = ConvertTo-Json -InputObject $Template -Depth 100 -Compress | ConvertFrom-Json -AsHashtable -Depth 100
    return Invoke-ScopedProjection $copy (Get-CustomerManagedRoutingProjection)
}
