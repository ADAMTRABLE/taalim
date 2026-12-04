import { describe, expect, it } from "vitest";
import { ago, ugx } from "../format";

describe("format", () => {
  it("writes shillings with thousands separators", () => {
    expect(ugx(0)).toBe("UGX 0");
    expect(ugx(1234500)).toBe("UGX 1,234,500");
  });
  it("describes how old saved data is", () => {
    expect(ago(Date.now() - 10_000)).toBe("just now");
    expect(ago(Date.now() - 5 * 60_000)).toBe("5 min ago");
    expect(ago(Date.now() - 3 * 3_600_000)).toBe("3 h ago");
  });
});
