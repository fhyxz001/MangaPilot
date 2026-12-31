#!/bin/bash
# 由安装、升级、配置回调及启动钩子共用。只读取飞牛已授权路径，不把向导输入当作路径。
set -euo pipefail
umask 027
fail() {
  printf '%s\n' "$1" > "${TRIM_TEMP_LOGFILE:-/dev/stderr}"
  exit 1
}

library=${wizard_library:-Manga}
doujin=${wizard_doujin:-Doujinshi}
mode=${wizard_library_mode:-ro}
[[ $library != "$doujin" && $library$doujin != */* && $library$doujin != *:* ]] || fail '请填写不同的主库与同人志目录名，不要填写路径。'
[[ $mode == ro || $mode == rw ]] || fail '主库挂载模式无效。'

dir=${TRIM_APPDEST:?}/docker
var=${TRIM_PKGVAR:?}
mkdir -p -- "$var"/{config,doujin,data/{library,downloads,staging,quarantine}} || fail '无法创建 MangaPilot 数据目录。'
output=$(mktemp "$dir/.compose.XXXXXXXX") || fail '无法写入应用编排目录。'
trap 'rm -f -- "$output"' EXIT
cat "$dir/base.yaml" > "$output"

# YAML 单引号转义与 Compose 美元符转义是两个独立步骤。禁止自动创建丢失的 NAS 目录。
mount_dir() {
  local source=${1//\$/\$\$} target=${2//\$/\$\$}
  printf "      - type: bind\n        source: '%s'\n        target: '%s'\n        read_only: %s\n        bind:\n          propagation: rslave\n          create_host_path: false\n" \
    "${source//\'/\'\'}" "${target//\'/\'\'}" "$3" >> "$output"
}

paths=${TRIM_DATA_ACCESSIBLE_PATHS:-}
[[ $paths != *[[:cntrl:]]* ]] || fail '授权路径不能包含控制字符。'
IFS=: read -ra grants <<< "$paths"
seen=()
has_library=false
has_doujin=false
for path in "${grants[@]}"; do
  path=${path%/}
  [[ -n $path ]] || continue
  [[ $path =~ ^/vol[0-9]+/.+ && -d $path && -r $path && -x $path && $(realpath -e -- "$path") == "$path" ]] || fail '请授权可读的存储卷子目录，不能选软链接、失效挂载或系统目录。'
  for other in "${seen[@]}"; do
    [[ $path/ != "$other/"* && $other/ != "$path/"* ]] || fail '请不要同时授权父子目录或重复目录。'
  done
  seen+=("$path")
  case "${path##*/}" in
    "$library")
      [[ $has_library == false ]] || fail '有多个主库目录同名，请保留一个。'
      has_library=true
      readonly=true
      if [[ $mode == rw ]]; then
        [[ -w $path ]] || fail '请授予主库写权限，或将主库改为只读。'
        readonly=false
      fi
      mount_dir "$path" /data/library "$readonly" ;;
    "$doujin")
      [[ $has_doujin == false ]] || fail '有多个同人志目录同名，请保留一个。'
      has_doujin=true
      mount_dir "$path" /doujin true ;;
    *) mount_dir "$path" "$path" true ;;
  esac
done
if [[ $has_doujin == false ]]; then
  printf '%s\n' '      - "${TRIM_PKGVAR:?}/doujin:/doujin:ro"' >> "$output"
fi
mv -f -- "$output" "$dir/docker-compose.yaml" || fail '无法保存应用挂载配置。'
