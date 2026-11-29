# Rebuild PA_power_lines_57_counties_v50.zip from its parts and check it (PowerShell, run in this folder).
$parts = Get-ChildItem -Filter "PA_power_lines_57_counties_v50.zip.part-*" | Sort-Object Name
$out = [IO.File]::Create("$PWD\PA_power_lines_57_counties_v50.zip")
foreach ($p in $parts) { $b = [IO.File]::ReadAllBytes($p.FullName); $out.Write($b, 0, $b.Length) }
$out.Close()
$want = (Get-Content "PA_power_lines_57_counties_v50.zip.sha256").Split(" ")[0]
$got = (Get-FileHash "PA_power_lines_57_counties_v50.zip" -Algorithm SHA256).Hash.ToLower()
if ($want -eq $got) { "OK: PA_power_lines_57_counties_v50.zip" } else { "CHECKSUM MISMATCH: PA_power_lines_57_counties_v50.zip" }
