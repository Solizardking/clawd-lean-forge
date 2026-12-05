import { Connection, PublicKey, Transaction, TransactionInstruction } from "@solana/web3.js";

/** Devnet / clawd chain only. Nothing here ever targets mainnet. */
export const DEVNET_RPC = "https://api.devnet.solana.com";
export const MEMO_PROGRAM_ID = new PublicKey("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDnU1sNr");

export function assertNotMainnet(label: string | undefined | null): void {
  const s = (label ?? "").toLowerCase();
  if (s.includes("mainnet") || s === "101" || s.includes("api.solana.com")) {
    throw new Error("mainnet guard: clawd-lean-forge only signs on devnet / clawd chain");
  }
}

/** A memo transaction carrying the forge report hash, for the user's own wallet to sign on devnet. */
export async function buildReceiptTx(payer: string, memo: string): Promise<Transaction> {
  const conn = new Connection(DEVNET_RPC, "confirmed");
  const { blockhash, lastValidBlockHeight } = await conn.getLatestBlockhash();
  const tx = new Transaction({ feePayer: new PublicKey(payer), blockhash, lastValidBlockHeight });
  tx.add(new TransactionInstruction({ programId: MEMO_PROGRAM_ID, keys: [], data: new TextEncoder().encode(memo) as Buffer }));
  return tx;
}

export async function sha256Hex(text: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
