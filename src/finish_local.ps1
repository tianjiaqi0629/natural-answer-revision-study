param([int]$DevPid,[int]$CalibrationPid,[int]$ServerPid,[string]$Python)
$ErrorActionPreference='Stop'
$project=Split-Path $PSScriptRoot -Parent
$run=Join-Path $project 'runs/full_v120_02'
foreach ($jobId in @($DevPid,$CalibrationPid)) {
    $job=Get-CimInstance Win32_Process -Filter "ProcessId=$jobId"
    if ($job -and $job.CommandLine -match 'run_study.py dev') { Wait-Process -Id $jobId -ErrorAction SilentlyContinue }
}
$dev=@(Get-ChildItem "$run/dev/N*/*/status.json")
if ($dev.Count -ne 40){throw "Incomplete development batch: $($dev.Count)"}
$calibration=@(Get-ChildItem "$run/calibration/N022/*/status.json")
if ($calibration.Count -ne 5){throw "Calibration incomplete"}
foreach ($method in 'B','Bplus','C','D','R'){
    $result=Get-Content "$run/calibration/N022/$method/status.json" -Raw|ConvertFrom-Json
    if($result.status -ne 'complete'){throw "Inspect calibration $method before proceeding"}
}
& $Python -B -X utf8 "$PSScriptRoot/score_study.py" dev
$server=Get-CimInstance Win32_Process -Filter "ProcessId=$ServerPid"
if ($server -and $server.Name -eq 'llama-server.exe' -and $server.CommandLine -match '--port 18237 '){
    Stop-Process -Id $ServerPid
    Wait-Process -Id $ServerPid -ErrorAction SilentlyContinue
}
$runtime=Join-Path (Split-Path $project -Parent) 'dag_report_revision_pilot/runtime'
$arguments=@('-m',"$runtime/qwen3-4b-instruct-2507.gguf",'--alias','qwen3-4b-instruct-2507-q4_K_M','--host','127.0.0.1','--port','18237','--ctx-size','24576','--parallel','3','--threads','8','--threads-batch','14','--n-gpu-layers','0','--chat-template','chatml','--cache-ram','0','--spec-type','ngram-simple','--spec-ngram-size-n','5','--draft-max','24')
$proc=Start-Process -FilePath "$runtime/bin/llama-server.exe" -ArgumentList $arguments -PassThru -WindowStyle Hidden -RedirectStandardError "$run/test-server.log" -RedirectStandardOutput "$run/test-server.stdout"
try {
    $ready=$false
    for($i=0;$i -lt 150;$i++){
        if($proc.HasExited){throw "Formal model server exited"}
        try{$ready=(Invoke-RestMethod http://127.0.0.1:18237/health -TimeoutSec 3).status -eq 'ok'}catch{}
        if($ready){break}
        Start-Sleep -Seconds 2
    }
    if(-not $ready){throw "Formal model server unavailable"}
    & $Python -B -X utf8 "$PSScriptRoot/run_study.py" test
    if($LASTEXITCODE){throw "Formal runner failed"}
    & $Python -B -X utf8 "$PSScriptRoot/score_study.py" test
    if($LASTEXITCODE){throw "Formal scoring export failed"}
} finally {
    if(-not $proc.HasExited){$proc.Kill();$proc.WaitForExit()}
}

