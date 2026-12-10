function [s, e] = detect_threshold_events(x, on, off, high, min_len, merge_len)
% DETECT_THRESHOLD_EVENTS  Threshold events with hysteresis, merging and minimum duration.
%   Enter when x crosses ON, leave when it crosses back past OFF (high=true: x > on / x < off;
%   high=false: x < on / x > off). Events <= merge_len samples apart are merged, then events
%   shorter than min_len samples are dropped. Returns 1-based starts S and inclusive ends E,
%   matching logtool.detect.threshold_runs (0-based start, exclusive end). Octave compatible.
x = x(:);
n = numel(x);
state = zeros(n, 1);
cur = 0;
for i = 1:n
  if high
    if x(i) > on, cur = 1; elseif x(i) < off, cur = 0; end
  else
    if x(i) < on, cur = 1; elseif x(i) > off, cur = 0; end
  end
  state(i) = cur;    % NaN satisfies neither test, so the state is held
end
d = diff([0; state; 0]);
s = find(d == 1);
e = find(d == -1) - 1;
if isempty(s)
  return;
end
keep = [true; (s(2:end) - e(1:end-1) - 1) > merge_len];
s = s(keep);
e = e([keep(2:end); true]);
long = (e - s + 1) >= min_len;
s = s(long);
e = e(long);
end
