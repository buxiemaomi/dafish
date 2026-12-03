# 大肥鱼仓库一键部署脚本（PowerShell）
# 用法：先在本机完成 GitHub 登录（gh auth login 或配置 Token），再运行：
#   .\deploy.ps1 -RepoName dafish -Pages

param(
    [string]$RepoName = "dafish",
    [switch]$Pages
)

$ErrorActionPreference = "Stop"
$repo = $RepoName

Write-Host "🐳 大肥鱼仓库部署脚本" -ForegroundColor Cyan
Write-Host "仓库名: $repo" -ForegroundColor Gray

# 检查 gh CLI
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Host "❌ 没找到 GitHub CLI (gh)。请先安装：winget install GitHub.cli" -ForegroundColor Red
    Write-Host "   或者直接用网页创建仓库后，走 git remote 方式推送。" -ForegroundColor Yellow
    exit 1
}

# 检查登录态
$auth = gh auth status 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ GitHub 未登录。请先运行：gh auth login" -ForegroundColor Red
    exit 1
}
Write-Host "✅ GitHub 已登录" -ForegroundColor Green

# 初始化 git
if (-not (Test-Path .git)) {
    git init
    Write-Host "✅ git 已初始化" -ForegroundColor Green
}
# 自动配置 git 身份（用 GitHub 账号，避免 commit 因身份缺失而失败）
$ghUser = gh api user --jq .login 2>$null
if ($LASTEXITCODE -eq 0 -and $ghUser) {
    $ghMail = gh api user --jq .email 2>$null
    if (-not $ghMail -or $ghMail -eq 'null') { $ghMail = "$ghUser@users.noreply.github.com" }
    git config user.name $ghUser
    git config user.email $ghMail
    Write-Host "✅ git 身份: $ghUser <$ghMail>" -ForegroundColor Green
}
git add .
git commit -m "🐟 大肥鱼资料库：设定、图库与 QQ 机器人"

# 创建远端仓库（public）
$exists = gh repo view $repo 2>&1
if ($LASTEXITCODE -eq 0) {
    Write-Host "ℹ️ 仓库 $repo 已存在，直接推送" -ForegroundColor Yellow
} else {
    gh repo create $repo --public --source=. --remote=origin --push
    Write-Host "✅ 仓库已创建并推送" -ForegroundColor Green
}
if (git remote -v | Select-String "origin") {
    git push -u origin HEAD
} else {
    gh repo create $repo --public --source=. --remote=origin --push
}

# 开 Pages
if ($Pages) {
    gh api -X PUT "repos/$(gh api user --jq .login)/$repo/pages" `
        -F source='{"branch":"main","path":"/docs"}' 2>$null
    Write-Host "✅ GitHub Pages 已启用（Source: /docs on main）" -ForegroundColor Green
    $user = gh api user --jq .login
    Write-Host "🌐 访问地址: https://$user.github.io/$repo/" -ForegroundColor Cyan
}

Write-Host "🎉 完成！" -ForegroundColor Green
