# AI_NOTES

This file records mistakes Claude Code made while helping me build the project and decisions where I chose a different approach.

I have included how I noticed each mistake, what was changed, and what I learned from it.

## AI mistakes

### 1. Claude selected an outdated model

**What happened:** Claude selected `llama-3.3-70b-versatile` as the default model based on its existing knowledge, without checking whether Groq still supported it.

**Why it was a problem:** The model was no longer available for my account, so the first API request failed.

**How I found it:** I ran the project and got a `404 model_not_found` error.

**What I changed:** I checked the models available through my Groq API key, tested a few options, and selected `openai/gpt-oss-120b`.

**What I learned:** AI can have outdated information. I should verify model availability before using a model in my project.

### 2. Claude missed automatic prompt caching

**What happened:** Claude initially considered caching only as something we could implement ourselves. It did not account for Groq's automatic prompt caching.

**Why it was a problem:** The same knowledge base was sent repeatedly, so some input tokens could be charged at a lower cached-input price. Ignoring this would make the cost comparison inaccurate.

**How I found it:** While checking Groq's official pricing and documentation, I found that prompt caching was automatic.

**What I changed:** I updated the response data to include cached input tokens and changed the cost calculation to use the cached-token price where applicable.

**What I learned:** Before calculating API costs, I should check how the provider actually charges for usage.

### 3. Claude's retry handling affected latency measurement

**What happened:** Claude initially relied on the SDK's automatic retries.

**Why it was a problem:** Retry waiting time was included in the response time measurement. This could make the comparison between the baseline and my version unfair.

**How I found it:** During the evaluation review, I checked how the latency timer worked and where retry delays happened.

**What I changed:** I moved retry handling outside the latency measurement and added a shared runner for both versions.

**What I learned:** I should understand what is included in a performance measurement before comparing results.

## Decisions against the AI

### Decision: Use the same latency measurement for both versions

**What Claude suggested:** Claude suggested keeping the existing timing methods because the difference was small and would not significantly affect the results.

**What I decided:** I decided to measure both versions in the same way so the comparison would be fair.

**Why I decided this:** I didn't want one version to have an advantage because of how its response time was measured. Both versions should be tested using the same conditions.

**Result:** I added two measurements: `latency_s` for the LLM call and `total_latency_s` for the complete question, and documented the difference in the README.
