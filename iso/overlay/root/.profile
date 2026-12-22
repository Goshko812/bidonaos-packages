export PATH=/usr/local/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/sbin:/bin
export TERM="${TERM:-linux}"

if [ -f /etc/bidonaos-live ] && [ -x /usr/bin/bidona-installer ]; then
    case "$(tty 2>/dev/null)" in
        /dev/tty1|/dev/ttyS0|/dev/hvc0)
            echo "Starting BidonaOS installer..."
            /usr/bin/bidona-installer
            echo
            echo "Installer exited. You are in the live root shell."
            ;;
    esac
fi
