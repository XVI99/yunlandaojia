@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "JAVA_HOME=F:\_JavaProject\ruoyi\jdkDownload\jdk-11.0.27_windows-x64_bin\jdk-11.0.27"
set "PATH=%JAVA_HOME%\bin;%PATH%"
pushd "%~dp0"
call "E:\MavenApplication\apache-maven-3.9.4\bin\mvn.cmd" %*
set "MAVEN_EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %MAVEN_EXIT_CODE%
