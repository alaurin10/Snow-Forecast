// What kind of device this is, for push alerts and the Install row in Settings.

export function isIOS(): boolean {
	return typeof navigator !== 'undefined' && /iPad|iPhone|iPod/.test(navigator.userAgent);
}

/** Opened from the Home Screen or as an installed app, not in a browser tab. */
export function isStandalone(): boolean {
	if (typeof window === 'undefined') return false;
	return (
		window.matchMedia?.('(display-mode: standalone)').matches === true ||
		(navigator as unknown as { standalone?: boolean }).standalone === true
	);
}

/** How to install the app on this device, in a few words, or null once installed. */
export function installHint(): string | null {
	if (typeof window === 'undefined' || isStandalone()) return null;
	if (isIOS()) return 'In Safari: Share, then Add to Home Screen';
	if (/Android/.test(navigator.userAgent)) return 'In Chrome: ⋮ menu, then Install app';
	return 'From the browser’s address bar or menu';
}
