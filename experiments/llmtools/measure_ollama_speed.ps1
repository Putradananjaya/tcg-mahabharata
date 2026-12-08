# Measures Ollama speed on this PC with the exact longest request of the IDEA HCI paper:
# mode sim_lore, run seed 30000000, iteration 10, 5,247 prompt tokens
# (rebuilt from results/ideahci/phase2_llm.json; prompt sha256 matches the stored one).
# Settings as in the paper: qwen3.5:9b, think false, temperature 0.7, num_ctx 12288, num_predict 2048.
# Run it ONCE after Ollama starts: a second run can reuse the cached prompt and look faster.
$ErrorActionPreference = "Stop"
$payloadPath = Join-Path $PSScriptRoot "ollama_speed_payload.json"
$body = [System.Text.Encoding]::UTF8.GetBytes((Get-Content -Raw -Encoding UTF8 $payloadPath))

Write-Host "Sending the request (this can take several minutes)..."
$t0 = Get-Date
$r = Invoke-RestMethod -Uri "http://localhost:11434/api/generate" -Method Post -Body $body `
    -ContentType "application/json; charset=utf-8" -TimeoutSec 3600
$wall = ((Get-Date) - $t0).TotalSeconds

$ns = 1e9
$load = $r.load_duration / $ns
$promptS = $r.prompt_eval_duration / $ns
$evalS = $r.eval_duration / $ns
""
"wall time - load     : {0:N1} s   (Mac, same request: 128.2 s)" -f ($wall - $load)
"load duration        : {0:N1} s" -f $load
"prompt tokens        : {0}   (Mac: 5247)" -f $r.prompt_eval_count
"prompt eval rate     : {0:N1} tok/s   (Mac, same request: 68.0 tok/s)" -f ($r.prompt_eval_count / $promptS)
"output tokens        : {0}   (Mac: 445)" -f $r.eval_count
"eval rate            : {0:N2} tok/s   (Mac, same request: 8.75 tok/s)" -f ($r.eval_count / $evalS)
"done reason          : {0}" -f $r.done_reason
""
ollama ps
