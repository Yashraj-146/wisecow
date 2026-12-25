#!/usr/bin/env bash
#
# Wisecow: a small web server written in Bash.
#
#   wisecow.sh            start the server
#   wisecow.sh --handle   answer one request on stdin/stdout (started by socat)
#
# socat only accepts connections. Bash reads every request and writes every reply.

set -uo pipefail
umask 077
export LC_ALL=C   # count bytes, not characters

readonly SRVPORT=4499
readonly MAX_CONNECTIONS=20
readonly REQUEST_TIMEOUT=5      # seconds to receive the whole request
readonly COMMAND_TIMEOUT=2      # seconds for fortune and for cowsay
readonly SHUTDOWN_TIMEOUT=8     # seconds to let current requests finish
readonly MAX_REQUEST_LINE=2048  # bytes
readonly MAX_HEADER_BYTES=8192  # bytes, all headers together
readonly MAX_HEADERS=50

log() { printf '%s\n' "$*" >&2; }

# ---------------------------------------------------------------- one request

METHOD=""
TARGET=""

# respond STATUS TYPE BODY_FILE [EXTRA_HEADER]
respond() {
	local status=$1 type=$2 file=$3 extra=${4:-} length
	length=$(wc -c <"$file")
	printf 'HTTP/1.1 %s\r\n' "$status"
	printf 'Content-Type: %s; charset=utf-8\r\n' "$type"
	printf 'Content-Length: %d\r\n' "$length"
	[[ -n $extra ]] && printf '%s\r\n' "$extra"
	printf 'Cache-Control: no-store\r\n'
	printf 'X-Content-Type-Options: nosniff\r\n'
	printf 'Connection: close\r\n\r\n'
	[[ $METHOD == HEAD ]] || cat "$file"
	# Health checks run every few seconds, so they are not logged.
	[[ $TARGET == /health ]] || log "${METHOD:--} ${TARGET:--} $status"
}

# fail STATUS [EXTRA_HEADER]: send an error, then stop.
fail() {
	printf '%s\n' "$1" >"$WORK_DIR/body"
	respond "$1" text/plain "$WORK_DIR/body" "${2:-}"
	# Throw away a little unread input. Without this, the client could see a
	# connection reset instead of the error message.
	timeout 1 head -c 65536 >/dev/null
	exit 0
}

# read_line MAX_BYTES STATUS_IF_TOO_LONG: puts one line in LINE.
read_line() {
	local max=$1 too_long=$2 left=$((DEADLINE - SECONDS)) rc
	((left > 0)) || fail "408 Request Timeout"
	IFS= read -r -t "$left" -n "$((max + 1))" LINE
	rc=$?
	((rc > 128)) && fail "408 Request Timeout"
	((${#LINE} > max)) && fail "$too_long"
	if ((rc != 0)); then
		# Connection opened and closed without sending anything.
		[[ -z $LINE && -z $METHOD ]] && exit 0
		fail "400 Bad Request"
	fi
	LINE=${LINE%$'\r'}
	[[ ${LINE//$'\t'/} == *[[:cntrl:]]* ]] && fail "400 Bad Request"
	return 0
}

read_request() {
	local request_re='^([A-Za-z]+) ([^ ]+) HTTP/([0-9]\.[0-9])$'
	local header_re='^([A-Za-z0-9_-]+):[[:blank:]]*(.*)$'
	local path_re='^/[A-Za-z0-9._~%!$&()*+,;=:@/?-]*$'
	local version method target name value count=0 hosts=0 budget=$MAX_HEADER_BYTES

	read_line "$MAX_REQUEST_LINE" "414 URI Too Long"
	[[ $LINE =~ $request_re ]] || fail "400 Bad Request"
	method=${BASH_REMATCH[1]} target=${BASH_REMATCH[2]} version=${BASH_REMATCH[3]}
	[[ $target =~ $path_re ]] || fail "400 Bad Request"
	METHOD=$method
	TARGET=${target%%\?*}
	[[ $version == 1.0 || $version == 1.1 ]] || fail "505 HTTP Version Not Supported"

	while :; do
		read_line "$budget" "431 Request Header Fields Too Large"
		[[ -z $LINE ]] && break
		budget=$((budget - ${#LINE}))
		((++count <= MAX_HEADERS)) || fail "431 Request Header Fields Too Large"
		[[ $LINE =~ $header_re ]] || fail "400 Bad Request"
		name=${BASH_REMATCH[1],,} value=${BASH_REMATCH[2]}
		case $name in
			host) ((++hosts)) ;;
			transfer-encoding) fail "413 Content Too Large" ;;
			content-length)
				[[ $value =~ ^[0-9]+[[:blank:]]*$ ]] || fail "400 Bad Request"
				[[ $value =~ ^0+[[:blank:]]*$ ]] || fail "413 Content Too Large"
				;;
		esac
	done

	((hosts <= 1)) || fail "400 Bad Request"
	[[ $version == 1.0 || $hosts == 1 ]] || fail "400 Bad Request"
}

escape_html() { sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

cow_page() {
	printf '<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="utf-8"><title>Wisecow</title></head>\n<body>\n<pre>\n'
	timeout "$COMMAND_TIMEOUT" fortune | timeout "$COMMAND_TIMEOUT" cowsay | escape_html || return 1
	printf '</pre>\n</body>\n</html>\n'
}

handle_request() {
	DEADLINE=$((SECONDS + REQUEST_TIMEOUT))
	WORK_DIR=$(mktemp -d "${WISECOW_RUN_DIR:-/tmp}/request.XXXXXXXX") || exit 1
	trap 'rm -rf -- "$WORK_DIR"' EXIT
	trap 'exit 143' TERM INT

	read_request
	[[ $METHOD == GET || $METHOD == HEAD ]] || fail "405 Method Not Allowed" "Allow: GET, HEAD"

	case $TARGET in
		/)
			cow_page >"$WORK_DIR/body" || fail "500 Internal Server Error"
			respond "200 OK" text/html "$WORK_DIR/body"
			;;
		/health)
			printf 'ok\n' >"$WORK_DIR/body"
			respond "200 OK" text/plain "$WORK_DIR/body"
			;;
		*) fail "404 Not Found" ;;
	esac
}

# --------------------------------------------------------------------- server

prerequisites() {
	local tool
	for tool in cowsay fortune socat timeout; do
		command -v "$tool" >/dev/null 2>&1 || {
			log "Install prerequisites. Missing: $tool"
			exit 1
		}
	done
}

requests_running() { compgen -G "$WISECOW_RUN_DIR/request.*" >/dev/null; }

shut_down() {
	trap '' TERM INT
	log "Stopping: no new connections, finishing current requests..."
	kill "$LISTENER" 2>/dev/null
	wait "$LISTENER" 2>/dev/null
	local end=$((SECONDS + SHUTDOWN_TIMEOUT))
	while requests_running && ((SECONDS < end)); do sleep 0.1; done
	log "Stopped."
	exit 0
}

serve() {
	prerequisites
	cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
	WISECOW_RUN_DIR=$(mktemp -d /tmp/wisecow.XXXXXXXX) || exit 1
	export WISECOW_RUN_DIR
	LISTENER=""
	trap 'rm -rf -- "$WISECOW_RUN_DIR"' EXIT
	trap shut_down TERM INT

	# nofork gives the connection straight to the handler, with no relay between.
	socat \
		"TCP4-LISTEN:$SRVPORT,reuseaddr,fork,backlog=128,max-children=$MAX_CONNECTIONS" \
		"EXEC:./wisecow.sh --handle,nofork" &
	LISTENER=$!
	log "Wisdom served on port=$SRVPORT..."
	wait "$LISTENER"
	log "The listener stopped unexpectedly."
	exit 1
}

case ${1:-} in
	--handle) handle_request ;;
	"") serve ;;
	*) log "Usage: wisecow.sh"; exit 2 ;;
esac
