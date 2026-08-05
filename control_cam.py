import threading, json, time, pathlib, datetime, os, argparse
import paramiko

def build_cal_cmd(video, username, out_path, preview_s):
	v = video
	cmd = [
		"rpicam-still",
		"--qt-preview",
		"--encoding png",
		f"--width {v['width']}",
		f"--height {v['height']}",
		f"--denoise {v.get('denoise', 'off')}",
		f"--shutter {v['shutter_us']}",
		f"--gain {v['gain']}",
		f"-t {int(preview_s*1000)}"
	]
	if not v.get("awb_enable", False):
		r,b = v["awb_gains"]
		cmd += [f"--awbgains {r},{b}"]
	cmd += [f"-o {out_path}"]
	display = ":0" #Or ":1 depending on VNC desktop"
	xauth = f"/home/{username}/.Xauthority"
	cmd = [f"DISPLAY={display}", f"XAUTHORITY={xauth}"] + cmd

	return " ".join(cmd)

def build_rpicam_cmd(video, out_path, duration_s):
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

def cam_video(cfg, cam):
	"""Global video params overlaid with any per-camera overrides.
	Any video-block key (e.g. gain, shutter_us, bitrate) set on an individual
	camera entry overrides the global value for that camera only."""
	video = dict(cfg["video"])
	for k, v in cam.items():
		if k in video:
			video[k] = v
	return video

# Parrallel start helper (scheduled absolute start)
def run_camera_scheduled(host, user, password, record_cmd, start_ns, expect_duration_s):
	# Wait until target time (nanoseconds since epoch) then run, flush to disk
	# This function wraps around run_on_pi
	wait_cmd = f"START_NS={start_ns}; while [ $(date +%s%N) -lt $START_NS ]; do sleep 0.005; done"
	full_cmd = f"set -e; {wait_cmd} && echo START CAPTURE && {record_cmd} && sync"
	# TODO: look at whether 5 needs to be changed to a param
	run_on_pi(host, user, password, full_cmd, expect_duration_s + 5)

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

def resolve_paths(cfg, session_name):
	"""Fill derived path fields on cfg/cameras from session_name."""
	pc_base = cfg.get("pc_base_dir", "").rstrip("/")
	for i, cam in enumerate(cfg["cameras"], start=1):
		user = cam["user"]
		cam["save_dir_pi"] = f"/home/{user}/{session_name}"
		cam["save_dir_cal_ext"] = f"/home/{user}/{session_name}/cal/ext"
		cam["download_dir_pc_cal"] = f"{pc_base}/{session_name}/calibration/extrinsics"
	cfg["download_dir_pc"] = f"{pc_base}/{session_name}/videos"

def append_to_jsonl(path, record:dict):
	pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
	with open(path, "a", encoding="utf-8") as f:
		f.write(json.dumps(record, ensure_ascii=False) + "\n")

def sftp_exists(host, user, password, remote_path):
    transport = paramiko.Transport((host, 22))
    transport.connect(username=user, password=password)
    sftp = paramiko.SFTPClient.from_transport(transport)
    try:
        sftp.stat(remote_path)
        ok = True
    except FileNotFoundError:
        ok = False
    sftp.close()
    transport.close()
    return ok

def ensure_remote_dir(host, user, password, remote_dir):
    """
    Ensure that a directory exists on the remote Pi, creating it if necessary.
    Creates parent directories as needed (like mkdir -p).
    """
    transport = paramiko.Transport((host, 22))
    transport.connect(username=user, password=password)
    sftp = paramiko.SFTPClient.from_transport(transport)

    # Split the path and create each directory level
    parts = remote_dir.strip('/').split('/')
    current_path = ''

    for part in parts:
        current_path += '/' + part
        try:
            sftp.stat(current_path)
        except FileNotFoundError:
            print(f"[{host}] Creating directory: {current_path}")
            sftp.mkdir(current_path)

    sftp.close()
    transport.close()

def main():
	# Parse command-line arguments
	parser = argparse.ArgumentParser(description="Control camera capture for motion capture")
	parser.add_argument("mode", nargs="?", default="record",
	                    choices=["record", "calibrate"],
	                    help="Operation mode: 'record' for normal recording, 'calibrate' for calibration")
	parser.add_argument("--session", default=None,
	                    help="Session name (overrides session_name in cam_config.json)")
	parser.add_argument("--duration", type=float, default=None,
	                    help="Record mode: recording duration in seconds (default 30). Calibrate mode: preview time before shutter (default 5).")
	args = parser.parse_args()

	# Set calibration flag based on argument
	cal = (args.mode == "calibrate")

	with open("cam_config.json", "r") as f:
		cfg = json.load(f)

	session_name = args.session or cfg.get("session_name")
	if not session_name:
		parser.error("session_name must be set in cam_config.json or passed via --session")
	resolve_paths(cfg, session_name)

	# Take this out of the for loop so that all files with the same run start with the same nominal timestamp
	t_now = datetime.datetime.now()
	ts = t_now.strftime("%Y%m%d_%H%M%S")

	if not cal:	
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

	threads = []
	dl_jobs = []

	if cal:
		preview_s = args.duration if args.duration is not None else 5.0
		for i, cam in enumerate(cfg["cameras"], start=1):
			host = cam["host"]
			user = cam["user"]
			password = cam["password"]
			save_dir_pi = cam.get("save_dir_cal_ext", "home/pi/")
			filename = f"cam{i:02d}_ext.png"
			remote_path = f"{save_dir_pi}/{filename}"

			ensure_remote_dir(host, user, password, save_dir_pi)

			record_cmd = build_cal_cmd(cam_video(cfg, cam), user, remote_path, preview_s)

			t = threading.Thread(
				target=run_on_pi,
				args=(host, user, password, record_cmd, preview_s),
				daemon=True
			)
			t.start()
			threads.append(t)

			local_dir = cam.get("download_dir_pc_cal", os.getcwd())
			dl_jobs.append((host, user, password, remote_path, local_dir))

		for t in threads:
			t.join()

		print("\n--- Downloading calibration images ---")
		for host, user, password, remote_path, local_dir in dl_jobs:
			sftp_download(host, user, password, remote_path, local_dir)

	else:
		duration_s = args.duration if args.duration is not None else 30.0
		# Schedule a common start a few seconds into the future
		lead_seconds = 7.0
		start_ns = int((time.time() + lead_seconds) * 1e9)
		for cam in cfg["cameras"]:
			host = cam["host"]
			user = cam["user"]
			password = cam["password"]
			save_dir_pi = cam.get("save_dir_pi", "home/pi/Videos")

			# Ensure the output directory exists on the Pi
			ensure_remote_dir(host, user, password, save_dir_pi)

			#Make a filename that embeds camera + timestamp
			name = cam.get("name", host).replace(" ", "_")
			ext = cfg["video"].get("container", "h264").lower()
			if ext not in ("mp4", "h264"):
				ext = "h264"
			filename = f"{name}_{ts}@{cfg['video']['framerate']}p.{ext}"
			remote_path = f"{save_dir_pi}/{filename}"

	
			record_cmd = build_rpicam_cmd(cam_video(cfg, cam), remote_path, duration_s)

			t = threading.Thread(
				target=run_camera_scheduled,
				args=(host, user, password, record_cmd, start_ns, duration_s),
				daemon=True
			)
			t.start()
			threads.append(t)
			dl_jobs.append((host, user, password, remote_path, duration_s))

			# wait for threads to finish
		for t in threads:
			t.join()

		# Download to PC
		local_dir = cfg.get("download_dir_pc", os.getcwd())
		for host, user, password, remote_path, _ in dl_jobs:
			if not sftp_exists(host, user, password, remote_path):
				print(f"[{host}] WARNING: expected file not found: {remote_path}")
				continue
			local_path = sftp_download(host, user, password, remote_path, local_dir)
			print(f"[{host}] Downloaded -> {local_path}")

if __name__ == '__main__':
	main()