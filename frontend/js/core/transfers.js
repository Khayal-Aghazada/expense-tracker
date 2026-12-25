import { toApiAmount, toMajor } from "./format.js";

export const TRANSFER_TYPE = "TRANSFER";
const ROW_PREFIX = "transfer-";
const WALL_CLOCK_LENGTH = 19;
const MINUTE_LENGTH = 16;

export function isTransferRow(row) {
  return row.type === TRANSFER_TYPE;
}

export function toTransferRow(transfer) {
  return {
    ...transfer,
    id: `${ROW_PREFIX}${transfer.id}`,
    transfer_id: transfer.id,
    type: TRANSFER_TYPE,
    amount: toMajor(transfer.amount_out),
    amount_out: toMajor(transfer.amount_out),
    amount_in: toMajor(transfer.amount_in),
    card_label: `${transfer.from_card_label} → ${transfer.to_card_label}`,
    occurred_at: transfer.occurred_at.slice(0, WALL_CLOCK_LENGTH),
  };
}

export function splitRowIds(ids) {
  const transferIds = ids.filter((id) => String(id).startsWith(ROW_PREFIX)).map((id) => Number(id.slice(ROW_PREFIX.length)));
  return { transferIds, transactionIds: ids.filter((id) => !String(id).startsWith(ROW_PREFIX)) };
}

export function toTransferPayload(values, crossCurrency) {
  const { occurred_at, from_card_id, to_card_id, amount_out, amount_in, comments, version } = values;
  return {
    occurred_at: occurred_at.length === MINUTE_LENGTH ? `${occurred_at}:00` : occurred_at,
    from_card_id,
    to_card_id,
    amount_out: toApiAmount(amount_out.replace(",", ".")),
    amount_in: crossCurrency ? toApiAmount(amount_in.replace(",", ".")) : undefined,
    comments: comments.trim() || null,
    version,
  };
}
