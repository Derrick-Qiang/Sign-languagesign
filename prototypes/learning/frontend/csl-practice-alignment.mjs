function prefixMatchLengths(reference, words) {
  const lengths = Array.from({ length: reference.length + 1 }, () => new Uint32Array(words.length + 1));
  for (let i = 1; i <= reference.length; i++) {
    for (let j = 1; j <= words.length; j++) {
      lengths[i][j] = reference[i - 1] === words[j - 1]
        ? lengths[i - 1][j - 1] + 1
        : Math.max(lengths[i - 1][j], lengths[i][j - 1]);
    }
  }
  return lengths;
}

function describeMatch(options, canSkip, unmatched) {
  if (!options.length) return [unmatched, null];
  if (options.length > 1 || canSkip) return ['ambiguous', null];
  return ['matched', options[0]];
}

/** Compare exact Gloss in order and expose only links shared by every best alignment. */
export function alignCslPractice(reference, words) {
  const observed = words.map(word => word.text);
  const targetCount = reference.length;
  const wordCount = observed.length;
  const prefix = prefixMatchLengths(reference, observed);
  const suffix = prefixMatchLengths([...reference].reverse(), [...observed].reverse());
  const longest = prefix[targetCount][wordCount];
  const targetLinks = reference.map(() => []);
  const wordLinks = observed.map(() => []);

  for (let i = 0; i < targetCount; i++) {
    for (let j = 0; j < wordCount; j++) {
      // A best alignment uses this exact pair if its prefix and suffix can attain the same total.
      if (reference[i] === observed[j] && prefix[i][j] + 1 + suffix[targetCount - i - 1][wordCount - j - 1] === longest) {
        targetLinks[i].push(j);
        wordLinks[j].push(i);
      }
    }
  }

  return {
    reference: targetLinks.map((options, i) => {
      // Test every cut in the observed words while excluding this one target.
      const canSkip = prefix[i].some((before, j) => before + suffix[targetCount - i - 1][wordCount - j] === longest);
      const [status, wordIndex] = describeMatch(options, canSkip, 'missing');
      return { status, wordIndex };
    }),
    words: wordLinks.map((options, j) => {
      // Test every cut in the reference while excluding this one observed word.
      const canSkip = prefix.some((before, i) => before[j] + suffix[targetCount - i][wordCount - j - 1] === longest);
      const [status, referenceIndex] = describeMatch(options, canSkip, 'extra');
      return { status, referenceIndex };
    }),
    complete: longest > 0 && longest === targetCount && longest === wordCount,
  };
}
