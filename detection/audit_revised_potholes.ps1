$ErrorActionPreference = 'Stop'
$root = 'D:\Capston disign\Computer-vision\runs\multi-facility-20261202\revised-hard-test-20261202'
$rows = Get-Content -Raw -LiteralPath (Join-Path $root 'manifest.json') | ConvertFrom-Json
$lookup = @{}
foreach ($row in $rows) { $lookup[[IO.Path]::GetFileName($row.image)] = $row }
$counts = @{ old = @{truth = 0; matched = 0; images = 0}; close_added = @{truth = 0; matched = 0; images = 0} }
foreach ($line in [IO.File]::ReadLines((Join-Path $root 'evaluation-new\detections.jsonl'))) {
    $entry = $line | ConvertFrom-Json
    $meta = $lookup[$entry.image]
    $source = if ($meta.kind -eq 'pothole' -and $meta.origin -eq 'new_multi_facility') {'close_added'} else {'old'}
    $gt = @([IO.File]::ReadAllLines((Join-Path $root $meta.label)) | Where-Object { $_ -match '^0\s' })
    if ($gt.Count -eq 0) { continue }
    $original = Get-Content -LiteralPath (Join-Path $meta.source_session 'ground_truth.jsonl') -TotalCount 1 | ConvertFrom-Json
    $width = [double]$original.width; $height = [double]$original.height
    if ($width -le 0 -or $height -le 0) { throw 'Missing source image dimensions' }
    $boxes = @()
    foreach ($label in $gt) {
        $v = @($label -split '\s+' | ForEach-Object { [double]::Parse($_, [Globalization.CultureInfo]::InvariantCulture) })
        $boxes += ,@((($v[1]-$v[3]/2)*$width), (($v[2]-$v[4]/2)*$height), (($v[1]+$v[3]/2)*$width), (($v[2]+$v[4]/2)*$height))
    }
    $used = @{}
    foreach ($pred in @($entry.detections | Where-Object { $_.class_name -eq 'pothole' -and $_.confidence -ge .25 } | Sort-Object confidence -Descending)) {
        $best=0; $bestIndex=-1; $p=$pred.bbox_xyxy
        for ($i=0; $i -lt $boxes.Count; $i++) {
            if ($used.ContainsKey($i)) { continue }
            $b=$boxes[$i]; $iw=[Math]::Max(0,[Math]::Min($p[2],$b[2])-[Math]::Max($p[0],$b[0])); $ih=[Math]::Max(0,[Math]::Min($p[3],$b[3])-[Math]::Max($p[1],$b[1]))
            $intersection=$iw*$ih; $union=($p[2]-$p[0])*($p[3]-$p[1])+($b[2]-$b[0])*($b[3]-$b[1])-$intersection
            if ($union -gt 0 -and $intersection/$union -gt $best) { $best=$intersection/$union; $bestIndex=$i }
        }
        if ($best -ge .5) { $used[$bestIndex]=$true }
    }
    $counts[$source].truth += $boxes.Count; $counts[$source].matched += $used.Count; $counts[$source].images += 1
}
$counts | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $root 'pothole-source-results.json') -Encoding UTF8
$counts | ConvertTo-Json -Depth 4
