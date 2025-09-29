import json, time, pathlib, datetime, os
import paramiko

# Add-on: also generate a config file which gets transferred with the video file - in future you will want to change the video properties
# No need for additional file, it's best if we update a line in a CSV with params and link that to the datetime

def build_libcamera_cmd(video, out_path, duration_s):
	v = video
	#Base cmmand
	cmd = [
		"rpicam-vid",
		f"--width {v['width']}",
		f"--height {v['height']}",
		f"--framerate {v['framerate']}",
		f"--codec {v.get('codec', 'h264')}",
		f"--bitrate {v['bitrate']}",
		"--inline",
		f"--denoise {v.get('denoise', 'off')}",
		f"--shutter {v['shutter_us']}",
		f"--gain {v['gain']}",
		f"-t {int(duration_s*1000)}", #ms
		"--nopreview"
	]
	#AWB/colour handling
	if not v.get("awb_enable", False):
		r,b = v["awb_gains"]
		cmd += [f"--awbgains {r},{b}"]
	#Container/Output
	container = v.get("container", "mp4").lower()
	cmd += [f"-o {out_path}"]
	#join into a single shell command
	return " ".join(cmd)

def resolve_remote_path(host, user, password, path_with_tilde):
	"""Expand ~ on the remote to an absolute path (e.g., /home/pi)."""
	import paramiko
	if "~" not in path_with_tilde:
		return path_with_tilde
	ssh = paramiko.SSHClient()
	ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
	ssh.connect(host, username=user, password=password, look_for_keys=False)
	_, stdout, _ = ssh.exec_command("printf %s \"$HOME\"")
	remote_home = stdout.read().decode().strip()
	ssh.close()
	return path_with_tilde.replace("~", remote_home, 1)

def run_on_pi(host, user, password, command, expect_duration_s):
	ssh = paramiko.SSHClient()
	ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
	ssh.connect(host, username=user, password=password, look_for_keys=False)
	print(f"[{host}] Running:\n{command}\n")
	#Use a session that lets us stream stdout/stderr
	stdin, stdout, stderr = ssh.exec_command(command)
	#Optionally, print incremental output
	t0 = time.time()
	# Will this command get stuck?
	while not stdout.channel.exit_status_ready():
		#Print errors if any
		while stdout.channel.recv_ready():
			_ = stdout.channel.recv(1024)
		while stderr.channel.recv_stderr_ready():
			err = stderr.channel.recv_stderr(1024).decode(errors="ignore")
			if err.strip():
				print(f"[{host}][stderr] {err.strip()}")
		#Simple timeout guard
		if time.time() - t0 > (expect_duration_s + 30):
			print(f"[{host}] Timeout guard hit; attempting to close")
			stdout.channel.close()
			break
		time.sleep(0.2)

	exit_code = stdout.channel.recv_exit_status()
	ssh.close()
	print(f"[{host}] Done (exit={exit_code})")
	return exit_code

def sftp_download(host, user, password, remote_path, local_dir):
	pathlib.Path(local_dir).mkdir(parents=True, exist_ok=True)
	local_path = os.path.join(local_dir, os.path.basename(remote_path))
	transport = paramiko.Transport((host, 22))
	transport.connect(username=user, password=password)
	sftp = paramiko.SFTPClient.from_transport(transport)
	print(f"[{host}] Downloading {remote_path} -> {local_path}")
	sftp.get(remote_path, local_path)
	sftp.close()
	transport.close()
	return local_path

def append_to_jsonl(path, record:dict):
	pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
	with open(path, "a", encoding="utf-8") as f:
		f.write(json.dumps(record, ensure_ascii=False) + "\n")

def main():
	with open("cam_config.json", "r") as f:
		cfg = json.load(f)

	# Take this out of the for loop so that all files with the same run start with the same nominal timestamp
	t_now = datetime.datetime.now()
	ts = t_now.strftime("%Y%m%d_%H%M%S")
	
	record = {
		"datetime_first_camera_iso": t_now.isoformat(timespec="seconds"),
		"width": cfg["video"]["width"],
		"height": cfg["video"]["height"],
		"framerate": cfg["video"]["framerate"],
		"bitrate": cfg["video"]["bitrate"],
		"shutter_us": cfg["video"]["shutter_us"],
		"gain": cfg["video"]["gain"],
		"awb": "auto" if cfg["video"].get("awb_enable", False) else f"manual({','.join(map(str, cfg['video'].get('awb_gains', [])))})",
		"denoise": cfg["video"]["denoise"]
	}

	append_to_jsonl("camera_run_logs.jsonl", record)

	for cam in cfg["cameras"]:
		host = cam["host"]
		user = cam["user"]
		password = cam["password"]
		save_dir_pi = cam.get("save_dir_pi", "home/pi/Videos")
		duration_s = cam.get("duration_s", 10)

		#Make a filename that embeds camera + timestamp
		name = cam.get("name", host).replace(" ", "_")
		ext = cfg["video"].get("container", "mp4").lower()
		if ext not in ("mp4", "h264"):
			ext = "mp4"
		filename = f"{name}_{ts}@{cfg['video']['framerate']}p.{ext}"
		save_dir_pi = cam.get("save_dir_pi", "~/Videos")
		save_dir_pi_abs = resolve_remote_path(host, user, password, save_dir_pi)
		remote_path = f"{save_dir_pi_abs}/{filename}"

		#Ensure that remote dir exists, then run rpicam-vid
		# mkdir_cmd = f"mkdir -p {save_dir_pi}"
		# # First run mkdir command
		# run_on_pi(host, user, password, mkdir_cmd, duration_s)

		record_cmd = build_libcamera_cmd(cfg["video"], remote_path, duration_s)
		# Kick off recording and wait for completion
		run_on_pi(host, user, password, record_cmd, duration_s)
		# Download to PC
		local_dir = cfg.get("download_dir_pc", os.getcwd())
		local_path = sftp_download(host, user, password, remote_path, local_dir)
		print(f"Saved to: {local_path}")

if __name__ == '__main__':
	main()