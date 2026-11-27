# Host-side snapshot taken during peak load: gateway process CPU (cores) + whole-machine CPU + docker stats.
param([int]$Seconds = 10)
$gwPid = (Get-NetTCPConnection -LocalPort 3000 -State Listen).OwningProcess | Select-Object -First 1
$p1 = Get-Process -Id $gwPid; $t1 = $p1.TotalProcessorTime.TotalSeconds
$sys = (Get-Counter '\Processor Information(_Total)\% Processor Time' -SampleInterval 1 -MaxSamples $Seconds).CounterSamples | ForEach-Object { $_.CookedValue }
$p2 = Get-Process -Id $gwPid; $t2 = $p2.TotalProcessorTime.TotalSeconds
"takenAt=$((Get-Date).ToUniversalTime().ToString('o'))"
"logicalProcessors=$([Environment]::ProcessorCount)"
"gateway_pid=$gwPid gateway_cpu_cores_avg=$([math]::Round(($t2-$t1)/$Seconds,3)) gateway_working_set_mb=$([math]::Round($p2.WorkingSet64/1MB,1))"
"system_cpu_percent_avg=$([math]::Round(($sys | Measure-Object -Average).Average,1)) (over ${Seconds}s)"
"--- docker stats --no-stream"
docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}"
