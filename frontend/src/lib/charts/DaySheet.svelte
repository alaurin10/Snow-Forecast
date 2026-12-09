<!-- One day, hour by hour, in a popup over the day list: the forecast chart at its hourly
     step with its metric chips, so the list stays where you left it underneath. -->
<script lang="ts">
	import type { BandOut, SkyOut } from '../types.gen';
	import type { UnitSystem } from '../units';
	import { monthDay, weekday } from '../time';
	import ForecastChart from './ForecastChart.svelte';
	import Sheet from '../components/Sheet.svelte';

	interface Props {
		band: BandOut;
		bands: BandOut[];
		units: UnitSystem;
		date: string;
		/** The day's first hour (a local ISO time). */
		start: string;
		onclose: () => void;
		/** How well you'll see on the mountain, and the location's bands for it. */
		sky?: SkyOut | null;
		skyBands?: BandOut[];
	}

	let { band, bands, units, date, start, onclose, sky = null, skyBands }: Props = $props();
</script>

<Sheet
	title="{weekday(date)} {monthDay(date)}, hour by hour"
	sub={band.label}
	width={780}
	{onclose}
>
	<ForecastChart {band} {bands} {units} range={1} {start} embedded {sky} {skyBands} />
</Sheet>
