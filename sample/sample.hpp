// Sample C++ header for syntax highlight testing

#ifndef SAMPLE_HPP
#define SAMPLE_HPP

#include <string>

namespace sample {

class Greeter {
public:
    explicit Greeter(const std::string& prefix = "Hi");
    void say(const std::string& who) const;

private:
    std::string prefix_;
};

}  // namespace sample

#endif
