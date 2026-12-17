# Windows PowerShell 5.1. Read metadata only, never load or run an add-in.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$root = $env:SW_MCP_INTEROP_DIR
$files = @(Get-ChildItem -LiteralPath $root -File -Filter 'SolidWorks.Interop.*.dll' | Sort-Object Name)
if (!$files.Count) { throw 'No SOLIDWORKS interop assemblies' }
$assemblies = @{}
foreach ($file in $files) {
    try {
        $assemblies[$file.Name] = [Reflection.Assembly]::ReflectionOnlyLoadFrom($file.FullName)
    } catch {
        $assemblies[$file.Name] = $_.Exception.Message
    }
}
foreach ($file in $files) {
    $assembly = $assemblies[$file.Name]
    $module = $file.BaseName.Substring('SolidWorks.Interop.'.Length).ToLowerInvariant()
    $errors = [Collections.Generic.List[string]]::new()
    $rows = [Collections.Generic.List[object]]::new()
    $version = $null
    try {
        if ($assembly -is [string]) { throw $assembly }
        $version = $assembly.GetName().Version.ToString()
        foreach ($type in $assembly.GetExportedTypes()) {
            try {
                if ($type.IsEnum) {
                    foreach ($field in $type.GetFields()) {
                        if ($field.IsLiteral) {
                            $rows.Add(@($type.Name, $field.Name, 'enum', $field.GetRawConstantValue()))
                        }
                    }
                } elseif ($type.IsInterface) {
                    $iid = $type.GUID.ToString()
                    $automation = $false
                    foreach ($attr in $type.CustomAttributes) {
                        if ($attr.AttributeType.Name -eq 'TypeLibTypeAttribute') {
                            $automation = [bool]($attr.ConstructorArguments[0].Value -band 4096)
                        }
                    }
                    foreach ($method in $type.GetMethods()) {
                        $dispatch = $null
                        foreach ($attribute in $method.CustomAttributes) {
                            if ($attribute.AttributeType.Name -eq 'DispIdAttribute') {
                                $dispatch = $attribute.ConstructorArguments[0].Value
                                break
                            }
                        }
                        $params = [Collections.Generic.List[object]]::new()
                        foreach ($param in $method.GetParameters()) {
                            $params.Add(@($param.Name, $param.ParameterType.Name, $param.IsOut, $param.IsOptional))
                        }
                        $kind = 'method'
                        $name = $method.Name
                        if ($method.IsSpecialName -and $name -cmatch '^(get|set)_(.+)$') {
                            $kind = $Matches[1]
                            $name = $Matches[2]
                        }
                        $rows.Add(@($type.Name, $name, $kind, $method.ReturnType.Name, $params.ToArray(), $iid, $dispatch, $automation))
                    }
                }
            } catch {
                $errors.Add($type.Name + ' ' + $_.Exception.Message)
            }
        }
    } catch {
        $errors.Add($_.Exception.Message)
    }
    # One JSON object per assembly. Keep partial results and report any skipped types.
    $record = @{module=$module;version=$version;errors=$errors.ToArray();rows=$rows.ToArray()}
    [Console]::WriteLine((ConvertTo-Json -InputObject $record -Depth 7 -Compress))
}
