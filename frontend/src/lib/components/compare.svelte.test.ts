// Compare's Add list, group menu and board: the list ticks nothing by itself, searches and
// stops at four; the groups menu opens, renames and deletes; the board reads every metric,
// drives the chart and always has its four rows.
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import CompareGroups from './CompareGroups.svelte';
import CompareAdd from './CompareAdd.svelte';
import CompareBoard from './CompareBoard.svelte';
import {
	boardRows,
	buildTimeline,
	emptyComparison,
	METRICS,
	windowFor,
	type Comparison,
	type Group
} from '../compare';
import whistler from '../fixtures/whistler.json';
import crystal from '../fixtures/crystal.json';
import type { Snapshot } from '../types.gen';

describe('CompareAdd', () => {
	afterEach(cleanup);
	const items = Array.from({ length: 9 }, (_, i) => ({
		id: `l${i}`,
		name: `Location ${i}`,
		region: i % 2 ? 'WA Cascades' : 'BC',
		kind: 'resort',
		stat: '1.0 in',
		ready: i !== 8
	}));

	it('ticks nothing by itself, searches past 8, and stops at 4', async () => {
		const ontoggle = vi.fn();
		const { rerender } = render(CompareAdd, { items, picked: [], ontoggle });
		expect(screen.queryAllByRole('button', { pressed: true })).toHaveLength(0);
		await fireEvent.input(screen.getByRole('searchbox'), { target: { value: 'cascades' } });
		expect(screen.getAllByRole('button')).toHaveLength(4);
		await rerender({ items, picked: items.slice(0, 4).map((i) => i.id), ontoggle });
		await fireEvent.input(screen.getByRole('searchbox'), { target: { value: '' } });
		expect((screen.getByRole('button', { name: /Location 5/ }) as HTMLButtonElement).disabled).toBe(
			true
		);
		expect((screen.getByRole('button', { name: /Location 3/ }) as HTMLButtonElement).disabled).toBe(
			false
		);
		expect(screen.getByText(/4 of 4 picked/)).toBeTruthy();
	});
});

describe('CompareGroups', () => {
	afterEach(cleanup);
	const groups: Group[] = [
		{ ...emptyComparison(), name: 'Washington touring', locs: ['rainy', 'crystal'] },
		{ ...emptyComparison(), name: 'BC', locs: ['whistler'] }
	];
	const props = {
		groups,
		current: 'Washington touring',
		nameOf: (id: string) => id.toUpperCase(),
		onopen: () => {},
		onnew: () => {},
		onrename: () => null,
		onmove: () => {},
		ondelete: () => {}
	};

	it('lists groups with their locations and marks the open one', async () => {
		const onopen = vi.fn();
		render(CompareGroups, { ...props, onopen });
		const open = screen.getByRole('button', { name: /^Washington touring/ });
		expect(open.getAttribute('aria-current')).toBe('true');
		expect(open.textContent).toContain('2 locations: RAINY, CRYSTAL');
		await fireEvent.click(screen.getByRole('button', { name: /^BC/ }));
		expect(onopen).toHaveBeenCalledWith(groups[1]);
	});

	it('renames, showing the error it gets back', async () => {
		const onrename = vi.fn(() => 'You already have a group with that name.');
		render(CompareGroups, { ...props, onrename });
		await fireEvent.click(screen.getByRole('button', { name: 'Edit groups' }));
		await fireEvent.click(screen.getByRole('button', { name: 'Rename BC' }));
		await fireEvent.input(screen.getByRole('textbox'), {
			target: { value: 'Washington touring' }
		});
		await fireEvent.click(screen.getByRole('button', { name: 'Save' }));
		expect(onrename).toHaveBeenCalledWith('BC', 'Washington touring');
		expect(screen.getByRole('alert').textContent).toContain('already have');
	});

	it('deletes from Edit', async () => {
		const ondelete = vi.fn();
		render(CompareGroups, { ...props, ondelete });
		await fireEvent.click(screen.getByRole('button', { name: 'Edit groups' }));
		await fireEvent.click(screen.getByRole('button', { name: 'Delete BC' }));
		expect(ondelete).toHaveBeenCalledWith('BC');
	});
});

describe('CompareBoard', () => {
	afterEach(cleanup);
	const locs = [
		{ id: 'whistler', name: 'Whistler', snap: whistler as unknown as Snapshot },
		{ id: 'crystal', name: 'Crystal Mountain', snap: crystal as unknown as Snapshot }
	];
	const timeline = buildTimeline(locs, 'mid', 5);
	const win = windowFor(timeline.slots, 5, null);
	const cmp: Comparison = { ...emptyComparison(), locs: locs.map((l) => l.id) };
	cmp.on = cmp.locs;
	const base = {
		rows: boardRows(timeline, cmp, win, { kind: 'days' }, 'metric'),
		metric: 'snow' as const,
		units: 'metric' as const,
		when: 'Wed Nov 4 – Mon Nov 9',
		onmetric: () => {}
	};

	it('has a row per location, its figures under each metric, the charted one marked', () => {
		const { container } = render(CompareBoard, base);
		const rows = [...container.querySelectorAll('tr.loc')];
		expect(rows.map((r) => r.querySelector('.nm')?.textContent)).toEqual([
			'Whistler',
			'Crystal Mountain'
		]);
		expect(
			[...rows[0].querySelectorAll('td')].map((td) => td.querySelector('.v')!.textContent)
		).toEqual(METRICS.map((m) => base.rows[0].cells[m].v));
		expect(screen.getByRole('button', { name: 'Snow', pressed: true })).toBeTruthy();
		expect(container.querySelector('.when')?.textContent).toContain('Wed Nov 4 – Mon Nov 9');
	});

	it('charts a metric from its heading or a figure under it; a name picks its location', async () => {
		const onmetric = vi.fn();
		const onselect = vi.fn();
		const { container } = render(CompareBoard, { ...base, onmetric, onselect });
		await fireEvent.click(screen.getByRole('button', { name: 'Wind gusts' }));
		expect(onmetric).toHaveBeenLastCalledWith('wind');
		await fireEvent.click(container.querySelector('tr.loc td[data-m="fl"] .v')!);
		expect(onmetric).toHaveBeenLastCalledWith('fl');
		await fireEvent.click(screen.getByRole('button', { name: /Crystal Mountain/ }));
		expect(onselect).toHaveBeenCalledWith('crystal');
	});

	it('always has four rows: locations, ones still loading, Add location, and room', async () => {
		const onadd = vi.fn();
		const { container } = render(CompareBoard, {
			...base,
			others: [{ id: 'rainy', name: 'Rainy Pass', slot: 2, note: 'Loading…' }],
			onadd
		});
		const rows = [...container.querySelectorAll('tbody tr')];
		expect(rows).toHaveLength(4);
		expect(rows[2].textContent).toContain('Rainy Pass');
		expect(rows[2].textContent).toContain('Loading…');
		await fireEvent.click(screen.getByRole('button', { name: 'Add location' }));
		expect(onadd).toHaveBeenCalled();
	});

	it('links the picked location to its forecast, and ✕ goes back to the days', async () => {
		const onclear = vi.fn();
		const href = (id: string) => `/location/${id}`;
		const { container, rerender } = render(CompareBoard, { ...base, href, onclear });
		expect(screen.queryByRole('link')).toBeNull();
		expect(container.querySelector('.clr.off')).toBeTruthy();
		await rerender({ ...base, href, onclear, selected: 'crystal', reading: true });
		expect(screen.getByRole('link', { name: /Crystal/ }).getAttribute('href')).toBe(
			'/location/crystal'
		);
		await fireEvent.click(screen.getByRole('button', { name: 'Back to the days in view' }));
		expect(onclear).toHaveBeenCalled();
	});
});
