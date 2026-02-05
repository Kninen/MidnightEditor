<?php
// Sample PHP file for syntax highlight testing

$name = "World";
$count = 42;
$pi = 3.14159;

function greet($name) {
    return "Hello, " . $name . "!";
}

class Greeter {
    private $prefix;

    public function __construct($prefix = "Hi") {
        $this->prefix = $prefix;
    }

    public function say($who) {
        echo $this->prefix . ", " . $who . "!\n";
    }
}

// Loop and conditionals
for ($i = 0; $i < 3; $i++) {
    if ($i % 2 === 0) {
        echo greet($name);
    } else {
        $g = new Greeter();
        $g->say("PHP");
    }
}

/* Multi-line comment:
   true, false, null
   function, class, return, echo
*/
?>
