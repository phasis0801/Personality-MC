@echo off
setlocal
pushd "%~dp0"
set "REPO=phasis0801/Personality-MC"
set "TAG=v8.1.10"
set "ASSET=NewSK_V8.1.10.zip"
set "SHA=3cb7d7218de0504575e9145e90e2666502f05f194974e8951e4e82306e1a731b"
if not exist "%ASSET%" (
  echo Place this script next to the exact release ZIP.
  goto :fail
)
powershell -NoProfile -Command "if ((Get-FileHash -Algorithm SHA256 -LiteralPath $env:ASSET).Hash.ToLowerInvariant() -ne $env:SHA) { exit 1 }"
if errorlevel 1 (
  echo ZIP checksum mismatch. No upload.
  goto :fail
)
where gh >nul 2>&1
if errorlevel 1 (
  echo GitHub CLI is required: winget install --id GitHub.cli -e
  goto :fail
)
gh auth status --hostname github.com >nul 2>&1
if errorlevel 1 (
  gh auth login --hostname github.com --web --git-protocol https
  if errorlevel 1 goto :fail
)
set "VIS="
for /f "delims=" %%V in ('gh repo view "%REPO%" --json visibility --jq .visibility') do set "VIS=%%V"
if /i not "%VIS%"=="PRIVATE" (
  echo Repository visibility or access could not be verified. No upload.
  goto :fail
)
gh release view "%TAG%" --repo "%REPO%" >nul 2>&1
if errorlevel 1 (
  gh release create "%TAG%" "%ASSET%" --repo "%REPO%" --title "NewSK V8.1.10" --notes "Sweep recovery, network retry limits, high-grade warning safety, and simple coordinate summon loop. Based on V8.1.9. 225 tests passed, 1 skipped." --draft
  if errorlevel 1 goto :fail
)
set "DIGEST="
for /f "delims=" %%D in ('gh api "repos/%REPO%/releases?per_page=100" --jq ".[] | select(.tag_name == \"%TAG%\") | .assets | select(length == 1) | .[] | select(.name == \"%ASSET%\" and .state == \"uploaded\") | .digest"') do set "DIGEST=%%D"
if /i not "%DIGEST%"=="sha256:%SHA%" (
  echo Release asset could not be verified. Do not publish. Check the draft.
  goto :fail
)
gh release edit "%TAG%" --repo "%REPO%" --draft=false --latest
if errorlevel 1 goto :fail
echo Published and verified: https://github.com/%REPO%/releases/tag/%TAG%
popd
pause
exit /b 0
:fail
echo Not published by this script. Check the message above.
popd
pause
exit /b 1
