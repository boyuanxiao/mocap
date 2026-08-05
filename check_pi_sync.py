"""Estimate cross-camera clock synchronisation by querying each Pi's clock over SSH.

Why not just `ssh pi date`? SSH round-trip latency is tens of ms and differs every
call, which dwarfs the sub-frame sync we care about (<17.9 ms at 56 fps). So a plain
sequential `date` loop can't measure sync at all.

Instead this uses the NTP / Cristian's-algorithm trick: timestamp THIS PC's clock
immediately before (t0) and after (t1) each remote clock read, and assume the remote
read happened at the midpoint (t0+t1)/2 (symmetric-latency assumption). Then

    offset(pi) = pi_time - (t0 + t1) / 2        # + = Pi ahead of PC, - = behind
    uncertainty = +/- rtt/2   where rtt = t1 - t0

Several samples are taken per Pi and the MINIMUM-RTT sample is kept, because low RTT
means least queuing/scheduling noise and therefore the tightest offset estimate --
this is exactly how NTP selects samples.

Absolute offsets are measured against this PC's clock; if the PC itself isn't NTP-
synced the absolute numbers shift, but the PAIRWISE differences between Pis -- the
cross-camera sync error that actually matters for triangulation -- are unaffected,
because the PC is a common reference that cancels out.

Note: this measures CLOCK sync only. The full capture sync also depends on rpicam-vid
startup latency and sensor readout, which no clock check can see -- the definitive
test remains Pose2Sim.synchronization() on a real capture.
"""

import json
import threading
import time
import paramiko

SAMPLES = 7          # clock reads per Pi; the min-RTT one is kept
CONFIG = "cam_config.json"


def load_cams(path=CONFIG):
	cfg = json.load(open(path))
	return cfg["cameras"]


def probe(cam, results):
	"""Read the Pi's clock SAMPLES times, keep the tightest (min-RTT) estimate."""
	host, user, pw = cam["host"], cam["user"], cam["password"]
	try:
		ssh = paramiko.SSHClient()
		ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
		ssh.connect(host, username=user, password=pw, look_for_keys=False, timeout=10)
		best = None  # (rtt, offset, pi_time)
		for _ in range(SAMPLES):
			t0 = time.time()
			_, stdout, _ = ssh.exec_command("date +%s.%N")
			out = stdout.read().decode().strip()
			t1 = time.time()
			try:
				pi_t = float(out)
			except ValueError:
				continue
			rtt = t1 - t0
			offset = pi_t - (t0 + t1) / 2
			if best is None or rtt < best[0]:
				best = (rtt, offset, pi_t)
		ssh.close()
		results[cam["name"]] = ({"rtt": best[0], "offset": best[1], "pi_time": best[2]}
		                        if best else {"error": "no valid samples"})
	except Exception as e:
		results[cam["name"]] = {"error": f"{type(e).__name__}: {e}"}


def main():
	cams = load_cams()
	results = {}
	threads = [threading.Thread(target=probe, args=(c, results), daemon=True) for c in cams]
	for t in threads:
		t.start()
	for t in threads:
		t.join()

	print(f"{'camera':<12}{'pi clock (epoch)':>20}{'offset vs PC (ms)':>20}{'+/-(ms)':>10}{'rtt(ms)':>10}")
	print("-" * 72)
	offsets = {}
	for c in cams:
		name = c["name"]
		r = results.get(name, {})
		if "error" in r:
			print(f"{name:<12}  ERROR: {r['error']}")
			continue
		off_ms, unc_ms, rtt_ms = r["offset"] * 1000, r["rtt"] / 2 * 1000, r["rtt"] * 1000
		offsets[name] = off_ms
		print(f"{name:<12}{r['pi_time']:>20.3f}{off_ms:>20.1f}{unc_ms:>10.1f}{rtt_ms:>10.1f}")

	if len(offsets) >= 2:
		spread = max(offsets.values()) - min(offsets.values())
		unc = max(r["rtt"] for r in results.values() if "rtt" in r) / 2 * 1000
		print()
		print(f"Cross-camera spread (max - min offset): {spread:.1f} ms")
		for fps in (56, 30):
			print(f"    = {spread/(1000/fps):.2f} frames @ {fps} fps  (1 frame = {1000/fps:.1f} ms)")
		print(f"Measurement noise floor ~ +/-{unc:.1f} ms (half worst RTT); "
		      f"a spread below this is within noise.")
		verdict = ("within one frame at 56 fps -> good to record"
		           if spread < 1000 / 56 else
		           "exceeds one frame at 56 fps -> let NTP settle and re-check")
		print(f"Verdict: {verdict}.")


if __name__ == "__main__":
	main()
