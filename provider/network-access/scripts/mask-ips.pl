#!/usr/bin/env perl
# Rule 6: no real IP addresses in the report. Filter evidence through this:
#   some-command | perl mask-ips.pl <campus-addr>=<lab-pc> [<addr>=<name> ...]
# Named addresses become <name>. Kept: the lab's own private addresses (underlay 10.20.x,
# WireGuard 10.19.0.x, tenant subnets 10.<vni>.20.x for VNI 100-254, the cloud API's pool),
# 127.x, 0.0.0.0, and masks such as 255.255.255.0. Every other IPv4 address becomes <ip>,
# 192.168.x included: home and campus networks often use it.
use strict; use warnings;
my %name;
for (@ARGV) { my ($a, $n) = split /=/, $_, 2; $name{$a} = "<$n>" if defined $n; }
@ARGV = ();
sub keep {
  my $a = shift;
  return 1 if $a =~ /^(10\.20\.|10\.19\.0\.|127\.|0\.0\.0\.0$|255\.)/;
  return 1 if $a =~ /^10\.(\d+)\.20\.\d+$/ && $1 >= 100 && $1 <= 254;
  return 0;
}
while (my $l = <STDIN>) {
  $l =~ s{(?<![\d.])((?:\d{1,3}\.){3}\d{1,3})(?![\d.])}{
    my $a = $1;
    exists $name{$a} ? $name{$a} : keep($a) ? $a : '<ip>'
  }ge;
  print $l;
}
