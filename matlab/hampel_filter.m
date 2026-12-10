function [y, isOut] = hampel_filter(x, k, nsig)
% HAMPEL_FILTER  Replace points further than nsig*MAD-sigma from the rolling median.
%   [y, isOut] = hampel_filter(x, k, nsig)  window = 2k+1 samples, mirror-padded edges
%   (end value not repeated), matching logtool.clean.hampel. Octave compatible.
x = x(:);
n = numel(x);
y = x;
isOut = false(n, 1);
if n <= k
  return;
end
xp = [flipud(x(2:k+1)); x; flipud(x(end-k:end-1))];
for i = 1:n
  w = xp(i:i+2*k);
  m = median(w);
  s = 1.4826 * median(abs(w - m));
  if abs(x(i) - m) > nsig * s
    isOut(i) = true;
    y(i) = m;
  end
end
end
