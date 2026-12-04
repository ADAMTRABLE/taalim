import { beforeEach, describe, expect, it } from "vitest";
import { tokenStore } from "../authStore";
import { queryClient } from "../queryClient";
import { enterSchoolSession, hasPlatformSession, returnToPlatform } from "../platformSession";

const platform = { access: "platform-access", refresh: "platform-refresh" };
const schoolA = { access: "school-a-access", refresh: "school-a-refresh" };

describe("platformSession", () => {
  beforeEach(() => {
    tokenStore.setTokens(null);
    queryClient.clear();
  });

  it("swaps to the school's tokens and remembers the platform sign-in", () => {
    tokenStore.setTokens(platform);
    enterSchoolSession(schoolA);
    expect(tokenStore.getTokens()).toEqual(schoolA);
    expect(hasPlatformSession()).toBe(true);
  });

  it("goes back to the platform tokens and forgets them", () => {
    tokenStore.setTokens(platform);
    enterSchoolSession(schoolA);
    expect(returnToPlatform()).toBe(true);
    expect(tokenStore.getTokens()).toEqual(platform);
    expect(hasPlatformSession()).toBe(false);
  });

  it("empties the query cache both ways so one school's data never shows in another view", () => {
    tokenStore.setTokens(platform);
    queryClient.setQueryData(["pupils"], ["secret"]);
    enterSchoolSession(schoolA);
    expect(queryClient.getQueryData(["pupils"])).toBeUndefined();
    queryClient.setQueryData(["pupils"], ["school a pupil"]);
    returnToPlatform();
    expect(queryClient.getQueryData(["pupils"])).toBeUndefined();
  });

  it("never saves a school's token as the platform's if opened twice", () => {
    tokenStore.setTokens(platform);
    enterSchoolSession(schoolA);
    enterSchoolSession({ access: "school-b-access", refresh: "school-b-refresh" });
    returnToPlatform();
    expect(tokenStore.getTokens()).toEqual(platform);
  });

  it("drops the saved platform sign-in when the person signs out inside a school", () => {
    tokenStore.setTokens(platform);
    enterSchoolSession(schoolA);
    tokenStore.setTokens(null);
    expect(hasPlatformSession()).toBe(false);
    expect(returnToPlatform()).toBe(false);
  });
});
