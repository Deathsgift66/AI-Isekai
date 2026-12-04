# slop_data

`slop_list.json` and `slop_list_trigrams.json` are copied unchanged from
[sam-paech/slop-score](https://github.com/sam-paech/slop-score) at commit
`289264ab2a0df1358ef81ced3c259610ea709514` (data/), under the MIT License below. Nothing else from that
repository is used; its CC-BY-SA `large_en.msgpack.gz` and Apache-2.0 `wordfreq.js` are deliberately not copied.

| file | sha256 |
| --- | --- |
| slop_list.json | fd3bc1e6019ca635b9ea143817eff97d86e03ac089ed746ba3766517e89c368c |
| slop_list_trigrams.json | 1532f37edddc4b1997ffc714bc9b128e425ca46f04c8b5fe6782a2102ea4d73a |

Both files were checked before copying: JSON arrays of one-string arrays, ASCII letters, spaces, apostrophes and hyphens
only (1,648 word entries, 1,632 distinct; 430 trigrams). They are read as data by `benchmarks/quality/slop.py`; no code is copied.

---

MIT License

Copyright (c) 2025 Sam Paech

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
