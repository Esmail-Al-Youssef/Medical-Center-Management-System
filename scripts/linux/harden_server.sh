#!/usr/bin/env bash
# تحصين خادم Ubuntu/Debian جديد (شغّله كـ root مرة واحدة): جدار ناري، fail2ban، تحديثات أمنية تلقائية، Docker.
# لا يعطّل دخول SSH بكلمة المرور إلا إذا مرّرت --disable-ssh-password (تأكد أن مفتاح SSH يعمل أولاً!).
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "شغّله كـ root (sudo)"; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y ufw fail2ban unattended-upgrades ca-certificates curl gnupg

# جدار ناري: SSH + HTTP + HTTPS فقط (قاعدة البيانات لا تُفتح للإنترنت)
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

# fail2ban لحماية SSH
cat >/etc/fail2ban/jail.d/mcms.local <<'EOF'
[sshd]
enabled = true
maxretry = 5
findtime = 10m
bantime = 1h
EOF
systemctl enable --now fail2ban

# تحديثات أمنية تلقائية
dpkg-reconfigure -f noninteractive unattended-upgrades

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

if [[ "${1:-}" == "--disable-ssh-password" ]]; then
  sed -i 's/^#\?PasswordAuthentication .*/PasswordAuthentication no/' /etc/ssh/sshd_config
  sed -i 's/^#\?PermitRootLogin .*/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config
  systemctl reload ssh || systemctl reload sshd
  echo "تم تعطيل دخول SSH بكلمة المرور."
fi
echo "تم التحصين. الخطوة التالية: scripts/linux/install.sh"
