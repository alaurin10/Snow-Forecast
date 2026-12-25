// How long the service worker (src/service-worker.ts) waits for the network before a saved
// copy is shown instead, kept here so it can be tested.

/** Answers that mean the server wasn't reached: a proxy's own (502, 504) and Cloudflare's
 *  (520 to 530, such as 530 when the site's tunnel is down). The app never sends these. */
export const unreachable = (status: number) =>
	status === 502 || status === 504 || (status >= 520 && status <= 530);

/**
 * The network's answer; or a saved copy, if there is one, when the network fails, hasn't
 * answered in `waitMs`, or its answer isn't one to show (`bad`). With no saved copy it
 * waits for the network, however long that takes; a failure is then thrown.
 */
export async function netOrSaved(
	net: Promise<Response>,
	saved: () => Promise<Response | undefined>,
	waitMs: number,
	bad: (status: number) => boolean = unreachable
): Promise<Response> {
	net.catch(() => {}); // one that fails after the copy was shown is nobody's error
	let timer: ReturnType<typeof setTimeout> | undefined;
	const slow = new Promise<null>((done) => (timer = setTimeout(() => done(null), waitMs)));
	try {
		const first = await Promise.race([net, slow]);
		if (first && !bad(first.status)) return first;
		return (await saved()) ?? (await net);
	} catch (e) {
		const copy = await saved();
		if (copy) return copy;
		throw e;
	} finally {
		clearTimeout(timer);
	}
}
