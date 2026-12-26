param([string]$Compiler = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$outDir = Join-Path $PSScriptRoot 'build'
New-Item -ItemType Directory -Path $outDir -Force | Out-Null
if (!$Compiler) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path -LiteralPath $vswhere) {
        $Compiler = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
        if ($Compiler) { $Compiler = Join-Path $Compiler 'VC\Auxiliary\Build\vcvars64.bat' }
    }
}
Push-Location $root
try {
    if ($Compiler -and $Compiler.EndsWith('.bat')) {
        # A fixed build-only batch file; no filesystem deletion/moving across shells.
        $batch = Join-Path $outDir 'compile.cmd'
        @"
@echo off
call "$Compiler" >nul
if errorlevel 1 exit /b 1
cl /nologo /std:c++14 /EHsc /W4 /WX /Itests\fakes /Isrc src\NNC6521.cpp tests\test_nnc6521.cpp /Fe:tests\build\test_nnc6521.exe /Fo:tests\build\ /link /INCREMENTAL:NO
if errorlevel 1 exit /b 1
cl /nologo /std:c++14 /EHsc /W3 /DNNC6521_TEST_CONSOLE /Itests\fakes /Isrc src\NNC6521.cpp tests\test_fullcontrol.cpp /Fe:tests\build\test_fullcontrol.exe /Fo:tests\build\ /link /INCREMENTAL:NO
if errorlevel 1 exit /b 1
cl /nologo /std:c++14 /EHsc /W4 /WX /Itests\fakes tests\test_soft_spi.cpp /Fe:tests\build\test_soft_spi.exe /Fo:tests\build\ /link /INCREMENTAL:NO
if errorlevel 1 exit /b 1
cl /nologo /std:c++14 /EHsc /W3 /DNNC6521_TEST_CONSOLE /DNNC6521_C6_HOST_TEST /Itests\fakes /Isrc src\NNC6521.cpp tests\test_c6_firmware.cpp /Fe:tests\build\test_c6_firmware.exe /Fo:tests\build\ /link /INCREMENTAL:NO
"@ | Set-Content -LiteralPath $batch -Encoding ASCII
        & $env:ComSpec /d /c $batch
    } else {
        if (!$Compiler) { $Compiler = 'g++' }
        & $Compiler -std=c++11 -Wall -Wextra -Werror -Itests/fakes -Isrc src/NNC6521.cpp tests/test_nnc6521.cpp -o tests/build/test_nnc6521.exe
        if ($LASTEXITCODE -ne 0) { throw 'Driver test compilation failed' }
        & $Compiler -std=c++11 -Wall -Wextra -DNNC6521_TEST_CONSOLE -Itests/fakes -Isrc src/NNC6521.cpp tests/test_fullcontrol.cpp -o tests/build/test_fullcontrol.exe
        if ($LASTEXITCODE -ne 0) { throw 'Console test compilation failed' }
        & $Compiler -std=c++11 -Wall -Wextra -Werror -Itests/fakes tests/test_soft_spi.cpp -o tests/build/test_soft_spi.exe
        if ($LASTEXITCODE -ne 0) { throw 'Software SPI test compilation failed' }
        & $Compiler -std=c++11 -Wall -Wextra -DNNC6521_TEST_CONSOLE -DNNC6521_C6_HOST_TEST -Itests/fakes -Isrc src/NNC6521.cpp tests/test_c6_firmware.cpp -o tests/build/test_c6_firmware.exe
    }
    if ($LASTEXITCODE -ne 0) { throw 'Host test compilation failed' }
    & (Join-Path $outDir 'test_nnc6521.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Host tests failed' }
    & (Join-Path $outDir 'test_fullcontrol.exe')
    if ($LASTEXITCODE -ne 0) { throw 'FullControl tests failed' }
    & (Join-Path $outDir 'test_soft_spi.exe')
    if ($LASTEXITCODE -ne 0) { throw 'Software SPI tests failed' }
    Write-Output 'PASS: CH5xx software SPI mode, bit order, return byte and timing requests'
    & (Join-Path $outDir 'test_c6_firmware.exe')
    if ($LASTEXITCODE -ne 0) { throw 'C6 firmware tests failed' }
} finally { Pop-Location }
