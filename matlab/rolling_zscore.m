function z = rolling_zscore(x, w)
% ROLLING_ZSCORE  z of each sample against the trailing window of w samples (current included,
%   population std). NaN for the first w-1 samples; 0 where the window is flat.
%   Matches logtool.detect.StreamingZScore for NaN-free input. Octave compatible.
x = x(:);
n = numel(x);
z = nan(n, 1);
EPS = 1e-8;
s1 = sum(x(1:w-1));
s2 = sum(x(1:w-1) .^ 2);
for i = w:n                 % running sums: O(n) time, O(1) extra memory
  s1 = s1 + x(i);
  s2 = s2 + x(i) ^ 2;
  if i > w
    s1 = s1 - x(i-w);
    s2 = s2 - x(i-w) ^ 2;
  end
  m = s1 / w;
  sd = sqrt(max(s2 / w - m ^ 2, 0));
  if sd <= EPS * (1 + abs(m))
    z(i) = 0;
  else
    z(i) = (x(i) - m) / sd;
  end
end
end
