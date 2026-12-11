/**
 * Balatro table tools for pi.
 *
 * The table is an MCP server named `balatro`. Its tools reach pi as
 * `mcp__balatro__balatro_<action>`, which repeats the server and the game in
 * every name. This extension registers one short-named tool per table action
 * and calls the server tool underneath.
 *
 * Result shape: a move answers with the server's own outcome line plus a
 * compact view of the table (state, the hand, the legal moves). Every third
 * move the full table view is included instead, so areas that change slowly
 * (jokers, consumables, shop) arrive without being asked for, while the
 * repeated snapshots that follow every move are not paid for every time. Each
 * area also has its own read tool.
 *
 * Scope: names and result shape only. The extension never scores, ranks, or
 * chooses cards, and it never changes what a move does.
 */

import type { ExtensionAPI, ExtensionToolContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

const SERVER = "balatro";
const tool = (action: string) => `mcp__${SERVER}__balatro_${action}`;

const FULL_EVERY = (() => {
	const parsed = Number.parseInt(process.env.BALATRO_BENCH_FULL_EVERY ?? "3", 10);
	return Number.isFinite(parsed) && parsed > 0 ? parsed : 3;
})();

type ToolContext = Pick<ExtensionToolContext, "executeTool">;

type Block = { type: string; text?: string };

function textOf(result: { content: Block[] }): string {
	return result.content
		.filter((block): block is { type: "text"; text: string } => block.type === "text")
		.map((block) => block.text)
		.join("\n");
}

async function call(ctx: ToolContext, name: string, args: Record<string, unknown>, signal?: AbortSignal) {
	const nested = await ctx.executeTool(name, args, { signal });
	return { ok: !nested.isError, text: textOf(nested.result) };
}

async function readTurn(ctx: ToolContext, signal?: AbortSignal): Promise<string> {
	const nested = await ctx.executeTool("read_mcp_resource", { server: SERVER, uri: "balatro://turn" }, { signal });
	return textOf(nested.result);
}

/** The state line, the hand, and the legal moves; nothing that stays put between moves. */
function compact(turn: string): string {
	const state = turn.split("\n## ", 1)[0].replace(/^# Turn\n+/, "").trim();
	const hand = (turn.match(/## Hand [\s\S]*?(?=\n## |$)/)?.[0] ?? "").trim();
	const legal = (turn.match(/## Legal actions\n([\s\S]*?)(?=\n## |$)/)?.[1] ?? "")
		.split("\n")
		.map((line) => line.replace(/^- `/, "").replace(/`.*$/, "").replace(/^balatro_/, ""))
		.filter(Boolean);
	const moves = legal.length ? `Legal: ${legal.join(", ")}` : "";
	return [state, hand, moves].filter(Boolean).join("\n");
}

const CARDS = Type.Array(Type.Integer(), {
	description: "Card ids exactly as the table lists them, in play order.",
});

const ONE_CARD = Type.Integer({ description: "Card id exactly as the table lists it." });

export default function balatroTable(pi: ExtensionAPI): void {
	let moves = 0;

	async function move(ctx: ToolContext, action: string, args: Record<string, unknown>, signal?: AbortSignal) {
		const result = await call(ctx, tool(action), args, signal);
		if (!result.ok) {
			return { content: [{ type: "text" as const, text: result.text }], details: { action, ok: false } };
		}
		const outcome = result.text.split("\n", 1)[0];
		const turn = await readTurn(ctx, signal);
		const full = moves % FULL_EVERY === 0;
		moves += 1;
		const view = full ? turn.trim() : compact(turn);
		return { content: [{ type: "text" as const, text: `${outcome}\n${view}` }], details: { action, ok: true, full } };
	}

	function actionTool(definition: {
		name: string;
		action: string;
		snippet: string;
		description: string;
		parameters: ReturnType<typeof Type.Object>;
	}): void {
		pi.registerTool({
			name: definition.name,
			label: definition.name,
			description: definition.description,
			promptSnippet: definition.snippet,
			parameters: definition.parameters,
			reachesTools: () => "all",
			executionMode: "sequential",
			async execute(_toolCallId, params, signal, _onUpdate, ctx) {
				return move(ctx, definition.action, params as Record<string, unknown>, signal);
			},
		});
	}

	function readTool(definition: { name: string; uri: string; snippet: string; description: string }): void {
		pi.registerTool({
			name: definition.name,
			label: definition.name,
			description: definition.description,
			promptSnippet: definition.snippet,
			parameters: Type.Object({}),
			annotations: { readOnlyHint: true },
			reachesTools: () => "all",
			executionMode: "sequential",
			async execute(_toolCallId, _params, signal, _onUpdate, ctx) {
				const nested = await ctx.executeTool("read_mcp_resource", { server: SERVER, uri: definition.uri }, { signal });
				return { content: [{ type: "text" as const, text: textOf(nested.result) }], details: { uri: definition.uri } };
			},
		});
	}

	actionTool({
		name: "select_blind",
		action: "select_blind",
		snippet: "Accept the blind on deck and start its round",
		description: "Accept the blind on deck and start its round.",
		parameters: Type.Object({}),
	});
	actionTool({
		name: "skip_blind",
		action: "skip_blind",
		snippet: "Skip the blind on deck and take its tag",
		description: "Skip the blind on deck and take its tag reward.",
		parameters: Type.Object({}),
	});
	actionTool({
		name: "play_hand",
		action: "play_hand",
		snippet: "Play 1-5 cards from the hand",
		description: "Play 1-5 cards from the hand. List the ids in play order.",
		parameters: Type.Object({ card_ids: CARDS }),
	});
	actionTool({
		name: "discard_hand",
		action: "discard_hand",
		snippet: "Discard 1-5 cards from the hand",
		description: "Discard 1-5 cards from the hand and draw replacements.",
		parameters: Type.Object({ card_ids: CARDS }),
	});
	actionTool({
		name: "sort_hand",
		action: "sort_hand",
		snippet: "Sort the hand by rank or suit",
		description: 'Sort the hand by "rank" or "suit".',
		parameters: Type.Object({ mode: Type.Union([Type.Literal("rank"), Type.Literal("suit")]) }),
	});
	actionTool({
		name: "reorder_hand",
		action: "reorder_hand",
		snippet: "Set the left-to-right order of the hand",
		description: "Set the complete left-to-right order of the hand. List every hand card id exactly once.",
		parameters: Type.Object({ order: CARDS }),
	});
	actionTool({
		name: "reorder_jokers",
		action: "reorder_jokers",
		snippet: "Set the left-to-right order of the jokers",
		description: "Set the complete left-to-right order of the jokers. List every joker id exactly once.",
		parameters: Type.Object({ order: CARDS }),
	});
	actionTool({
		name: "cash_out",
		action: "cash_out",
		snippet: "Collect the round's payout after clearing its blind",
		description: "Collect the round's payout after clearing its blind.",
		parameters: Type.Object({}),
	});
	actionTool({
		name: "next_round",
		action: "next_round",
		snippet: "Leave the shop and face the next blind",
		description: "Leave the shop and face the next blind.",
		parameters: Type.Object({}),
	});
	actionTool({
		name: "buy_card",
		action: "buy_card",
		snippet: "Buy a card from the shop",
		description: "Buy a card from the shop and keep it.",
		parameters: Type.Object({ card_id: ONE_CARD }),
	});
	actionTool({
		name: "buy_and_use",
		action: "buy_and_use",
		snippet: "Buy a shop card and use it at once",
		description: "Buy a card from the shop and use it at once, optionally on target cards.",
		parameters: Type.Object({ card_id: ONE_CARD, target_ids: Type.Optional(CARDS) }),
	});
	actionTool({
		name: "redeem_voucher",
		action: "redeem_voucher",
		snippet: "Redeem a voucher from the shop",
		description: "Redeem a voucher from the shop. Its effect lasts the whole run.",
		parameters: Type.Object({ card_id: ONE_CARD }),
	});
	actionTool({
		name: "open_booster",
		action: "open_booster",
		snippet: "Open a booster pack from the shop",
		description: "Open a booster pack from the shop and show its cards.",
		parameters: Type.Object({ card_id: ONE_CARD }),
	});
	actionTool({
		name: "reroll_shop",
		action: "reroll_shop",
		snippet: "Reroll the shop's cards for sale",
		description: "Reroll the shop's cards for sale. Packs and vouchers are not rerolled.",
		parameters: Type.Object({}),
	});
	actionTool({
		name: "reroll_boss",
		action: "reroll_boss",
		snippet: "Reroll the boss blind ahead",
		description: "Reroll the boss blind ahead. Usable once per ante.",
		parameters: Type.Object({}),
	});
	actionTool({
		name: "sell_card",
		action: "sell_card",
		snippet: "Sell an owned joker or consumable",
		description: "Sell an owned joker or consumable for its sell value.",
		parameters: Type.Object({ card_id: ONE_CARD }),
	});
	actionTool({
		name: "use_consumable",
		action: "use_consumable",
		snippet: "Use an owned consumable",
		description: "Use an owned consumable, optionally on target cards.",
		parameters: Type.Object({ card_id: ONE_CARD, target_ids: Type.Optional(CARDS) }),
	});
	actionTool({
		name: "pick_pack_card",
		action: "pick_pack_card",
		snippet: "Take a card from the open booster pack",
		description: "Take a card from the open booster pack, optionally applying it to target cards.",
		parameters: Type.Object({ card_id: ONE_CARD, target_ids: Type.Optional(CARDS) }),
	});
	actionTool({
		name: "skip_pack",
		action: "skip_pack",
		snippet: "Close the open booster pack without taking a card",
		description: "Close the open booster pack without taking a card.",
		parameters: Type.Object({}),
	});

	pi.registerTool({
		name: "table_state",
		label: "table_state",
		description: "The table now: phase, ante, round, money, the blind and its chip progress, hands and discards left, the hand, and the legal moves.",
		promptSnippet: "Read the compact table state, the hand and the legal moves",
		parameters: Type.Object({}),
		annotations: { readOnlyHint: true },
		reachesTools: () => "all",
		executionMode: "sequential",
		async execute(_toolCallId, _params, signal, _onUpdate, ctx) {
			return { content: [{ type: "text" as const, text: compact(await readTurn(ctx, signal)) }], details: {} };
		},
	});

	readTool({
		name: "read_hand",
		uri: "balatro://hand",
		snippet: "Read the cards in hand and the hand levels",
		description: "Read the cards in hand with their ids, and the level of each poker hand.",
	});
	readTool({
		name: "read_jokers",
		uri: "balatro://jokers",
		snippet: "Read the owned jokers in scoring order",
		description: "Read the owned jokers in scoring order, with their ids.",
	});
	readTool({
		name: "read_consumables",
		uri: "balatro://consumables",
		snippet: "Read the owned consumables",
		description: "Read the owned consumables, with their ids.",
	});
	readTool({
		name: "read_shop",
		uri: "balatro://shop",
		snippet: "Read the shop's cards, boosters and vouchers",
		description: "Read the shop's cards for sale, boosters and vouchers, with prices and ids.",
	});
	readTool({
		name: "read_pack",
		uri: "balatro://pack",
		snippet: "Read the open booster pack and its cards",
		description: "Read the open booster pack and the cards it offers.",
	});
	readTool({
		name: "read_deck",
		uri: "balatro://deck",
		snippet: "Read the remaining deck as a multiset",
		description: "Read the remaining deck as a multiset. Draw order is not shown.",
	});
	readTool({
		name: "read_ante",
		uri: "balatro://ante",
		snippet: "Read the ante and each blind's chip target",
		description: "Read the ante, the blind ladder and each blind's chip target.",
	});
	readTool({
		name: "read_run",
		uri: "balatro://run",
		snippet: "Read run-wide state: deck, stake, money, slots, vouchers, tags",
		description: "Read run-wide state: deck, stake, ante, money, slots, vouchers and tags.",
	});

	pi.registerTool({
		name: "wiki_search",
		label: "wiki_search",
		description: "Search the table's reference book. Returns matching page titles with short excerpts.",
		promptSnippet: "Search the table's reference book by phrase",
		parameters: Type.Object({
			query: Type.String({ description: "Words to search for in page titles and text." }),
			limit: Type.Optional(Type.Integer({ description: "Maximum hits to return. Default 10." })),
		}),
		annotations: { readOnlyHint: true },
		reachesTools: () => "all",
		executionMode: "sequential",
		async execute(_toolCallId, params, signal, _onUpdate, ctx) {
			const result = await call(ctx, tool("wiki_search"), params as Record<string, unknown>, signal);
			return { content: [{ type: "text" as const, text: result.text }], details: { ok: result.ok } };
		},
	});

	pi.registerTool({
		name: "read_wiki",
		label: "read_wiki",
		description: "Read one page of the table's reference book by its exact title. Use wiki_search to find titles.",
		promptSnippet: "Read one page of the reference book by exact title",
		parameters: Type.Object({ title: Type.String({ description: "Page title exactly as wiki_search or read_wiki_index lists it." }) }),
		annotations: { readOnlyHint: true },
		reachesTools: () => "all",
		executionMode: "sequential",
		async execute(_toolCallId, params, signal, _onUpdate, ctx) {
			const nested = await ctx.executeTool("read_mcp_resource", { server: SERVER, uri: `balatro://wiki/${params.title}` }, { signal });
			return { content: [{ type: "text" as const, text: textOf(nested.result) }], details: { title: params.title } };
		},
	});

	readTool({
		name: "read_wiki_index",
		uri: "balatro://wiki/index",
		snippet: "List every page title in the reference book",
		description: "List every page title in the table's reference book.",
	});
}
