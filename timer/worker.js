// Cloudflare Worker: starts the "Collect radar" workflow on a cron trigger.
// GitHub's own schedule can be hours late, and IMS lists only about two hours.
// Needs one secret, GITHUB_TOKEN: a fine-grained token for this repository
// only, with the "Actions: read and write" permission.
const URL =
  "https://api.github.com/repos/rotemmalky/tipa-engine/actions/workflows/collect.yml/dispatches";

export default {
  async scheduled(event, env) {
    const response = await fetch(URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "radar-timer",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    // A failed start shows as a failed cron event in the Cloudflare dashboard.
    if (!response.ok) throw new Error(`GitHub answered ${response.status}`);
  },
};
